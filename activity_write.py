"""Activity details, step 3: write the activity details graphs and the review sheet (one line per Activity).

Usage: python3 activity_write.py ALIGN_JSON LINK_JSON PRODUCER_COMMIT OUT_DIR

Writes, per protocol:
  {pid}_activity_details.trig        detail entries with labels, items, attributes and quotes as printed, links to
                                     Activity IRIs (scope whole/items), page + quote-hash anchors, transcript
                                     bindings, sections, AI reasons, PROV (published: decided 2026-12-07)
  {pid}_activity_review.csv          one line per Activity with details, plus one line per detail with no Activity
An Activity is auto-accepted when every link to it was made by program (name match, SoA note, name rule 1.0.0) and
every linked detail passes the evidence check (all quotes on text pages found, all items found, no image pages).
"""
import csv
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
OA = Namespace("http://www.w3.org/ns/oa#")
BY = {"name match": "nameMatch", "SoA note": "soaNote", "name rule 1.0.0": "nameRule", "AI": "aiProposal"}


def evidence_ok(e):
    c = e["checks"]
    return (c["quotes_found"] == c["quotes_on_text_pages"] and c["items_covered"] == c["items_total"]
            and c["quotes_on_image_pages"] == 0)


def main():
    align_p, link_p, producer, out_dir = sys.argv[1:5]
    al = json.loads(Path(align_p).read_text())
    lk = json.loads(Path(link_p).read_text())
    pid = al["protocol_id"]
    acts = {a["xact_id"]: a for a in al["activities"]}
    ents = {e["entry_id"]: e for e in al["entries"]}
    ai = {d["entry_id"]: d for d in lk["details"]}
    file_iri = "https://kerfors.github.io/soa-tables/id/sha256/" + al["inputs"]["protocol_context"]["pdf_sha256"]
    base = file_iri + "/activity-details-v1"
    G = URIRef(base)
    pub = Dataset()
    pub.bind("ct", CT), pub.bind("oa", OA), pub.bind("prov", PROV), pub.bind("dct", DCTERMS)
    g = pub.graph(G)
    gt = g

    run = URIRef(base + "/run")
    g.add((G, RDF.type, CT.ActivityDetails))
    g.add((G, CT.aboutFile, URIRef(file_iri)))
    g.add((G, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, CT.alignRuleVersion, Literal(al["rule_version"])))
    g.add((run, CT.producerCommit, Literal(producer)))
    g.add((run, CT.linkModel, Literal(lk["model"])))
    g.add((run, CT.linkPromptSha256, Literal(lk["prompt_sha256"])))
    if lk.get("request_id"):
        g.add((run, CT.linkRequestId, Literal(lk["request_id"])))
    for name, inp in al["inputs"].items():
        u = URIRef(f"{base}/input/{name}")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(inp["sha256"])))

    # links per Activity: (entry_id, by, scope, items, basis_found)
    per_act = {}
    no_act = []
    for e in al["entries"]:
        for l in e["program_links"]:
            per_act.setdefault(l["xact_id"], []).append((e["entry_id"], l["by"], "whole", [], True))
        a = ai.get(e["entry_id"])
        if a:
            for l in a["links"]:
                if l["id_ok"] and l["items_ok"]:
                    per_act.setdefault(l["xact_id"], []).append(
                        (e["entry_id"], "AI", l["scope"], l["items"], l["basis_found"]))
            if not a["links"]:
                no_act.append((e, a))

    for e in al["entries"]:
        en = URIRef(f"{base}/{e['entry_id']}")
        g.add((en, RDF.type, OA.Annotation))
        g.add((en, RDF.type, CT.ActivityDetailReading))
        g.add((en, OA.motivatedBy, OA.describing))
        g.add((en, DCTERMS.isPartOf, G))
        g.add((en, CT.detailKind, CT["DetailKind-" + e["kind"]]))
        g.add((en, CT.contextPointer, Literal(e["pointer"])))
        for pg in e["pages"]:
            g.add((en, CT.onPage, URIRef(f"{file_iri}/page/{pg}")))
        for d in e["sections"]:
            g.add((en, CT.inSection if d["from"] == "structure" else CT.inTocEntry, URIRef(d["iri"])))
        for j, q in enumerate(e["quotes"], start=1):
            sel = URIRef(f"{en}/quote/{j}")
            g.add((en, OA.hasTarget, sel))
            g.add((sel, RDF.type, CT.QuoteHashSelector))
            g.add((sel, CT.onPage, URIRef(f"{file_iri}/page/{q['page']}")))
            g.add((sel, CT.quoteSha256, Literal(q["quote_sha256"])))
            st = ("imagePage" if q["image_page"] else "found" if q["found"] else
                  "foundOnOtherPage" if q["found_on_other_page"] else "notFound")
            g.add((sel, CT.alignment, CT["Alignment-" + st]))
            for b in (q["found"] or {}).get("elements", []):
                g.add((sel, CT.binding, URIRef(b)))
            gt.add((sel, CT.text, Literal(q["quote"])))
        for k, it in enumerate(e["items"], start=1):
            iu = URIRef(f"{en}/item/{k}")
            g.add((en, CT.hasItem, iu))
            g.add((iu, CT.position, Literal(k)))
            g.add((iu, CT.alignment, CT["Alignment-" + ("found" if it["covered"] else "notFound")]))
            for b in it["elements"]:
                g.add((iu, CT.binding, URIRef(b)))
            gt.add((iu, CT.text, Literal(it["item"])))
        gt.add((en, CT.label, Literal(e["label"])))
        attrs = {k: v for k, v in e["attrs"].items() if v not in (None, "", [])}
        if attrs:
            gt.add((en, CT.attributesJson, Literal(json.dumps(attrs, ensure_ascii=False))))
        a = ai.get(e["entry_id"])
        if a and a["reason"]:
            gt.add((en, CT.aiReason, Literal(a["reason"])))
        if a and not a["links"]:
            g.add((en, CT.noScheduledActivity, CT["NoActivity-" + a["no_activity_kind"].replace(" ", "_")]))

    rows = []
    for x in sorted(per_act, key=lambda x: x):
        act = acts[x]
        local = act["iri"].rsplit("/", 1)[1]
        all_program = all(by != "AI" for _, by, _, _, _ in per_act[x])
        ev_ok = all(evidence_ok(ents[eid]) for eid, *_ in per_act[x])
        basis_ok = all(bf for *_, bf in per_act[x])
        auto = all_program and ev_ok and basis_ok
        details = []
        why = set()
        for eid, by, scope, items, bf in per_act[x]:
            e = ents[eid]
            lnk = URIRef(f"{base}/{eid}/activity/{local}")
            g.add((URIRef(f"{base}/{eid}"), CT.forActivityLink, lnk))
            g.add((lnk, CT.activity, URIRef(act["iri"])))
            g.add((lnk, CT.linkBy, CT["LinkBy-" + BY[by]]))
            g.add((lnk, CT.scope, CT["Scope-" + scope]))
            for k in items:
                g.add((lnk, CT.item, URIRef(f"{base}/{eid}/item/{k}")))
            g.add((lnk, CT.reviewStatus, CT["ReviewStatus-" + ("autoAccepted" if auto else "toReview")]))
            n = len(items) if scope == "items" else len(e["items"])
            what = f"{e['kind']}: {e['label']}" + (f" ({n} item{'s' if n != 1 else ''})" if e["items"] else "")
            if scope == "items":
                what += " -> " + ", ".join(e["items"][k - 1]["item"] for k in items)
            details.append(f"{what} [{by}]")
            if by == "AI":
                why.add("AI link")
            if not bf:
                why.add("basis text not found")
            c = e["checks"]
            if c["quotes_on_image_pages"]:
                why.add("image pages")
            if c["quotes_found"] < c["quotes_on_text_pages"]:
                why.add("quote not found")
            if c["items_covered"] < c["items_total"]:
                why.add("item not found")
        rows.append({"protocol": pid, "activity": act["name"], "activity_iri_local": local, "xact_id": x,
                     "status": "auto-accepted" if auto else "to review", "why_review": "; ".join(sorted(why)),
                     "details": " || ".join(details), "decision": "", "note": ""})
    for e, a in no_act:
        rows.append({"protocol": pid, "activity": "(no Activity)", "activity_iri_local": "", "xact_id": "",
                     "status": "to review", "why_review": f"no activity: {a['no_activity_kind']}",
                     "details": f"{e['kind']}: {e['label']} | sections: " +
                                ", ".join(f"{d['identifier']} {d['title']}".strip() for d in e["sections"]) +
                                f" | AI: {a['reason']}",
                     "decision": "", "note": ""})

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pub.serialize(out / f"{pid}_activity_details.trig", format="trig")
    with open(out / f"{pid}_activity_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
