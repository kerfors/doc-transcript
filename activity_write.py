"""Activity details, step 3: write the activity details graphs and the review sheet (one line per Activity).

Usage: python3 activity_write.py ALIGN_JSON LINK_JSON IMAGE_CHECK_JSON DECISIONS_JSON PRODUCER_COMMIT OUT_DIR

Writes, per protocol:
  {pid}_activity_details.trig        detail entries with labels, items, attributes and quotes as printed, links to
                                     Activity IRIs (scope whole/items) with the Activity's st:qualifiedKey for the
                                     label check (activity_keys.py), page + quote-hash anchors, transcript
                                     bindings, sections, AI reasons, PROV (published: decided 2026-12-07)
  {pid}_activity_review.csv          one line per Activity with details, plus one line per section for the details
                                     with no Activity
  {pid}_activity_review.json         the same lines with the details, quotes and checks behind them, for the review
                                     page (activity_review_page.py) and for other pages that show Activity details
                                     (schema activity-details-view 1.0, join on the Activity IRI in rows[].iri;
                                     activity_review_page.py adds the highlight boxes and writes the published 1.1)
DECISIONS_JSON is the protocol's review decisions sidecar ({pid}_activity_review_decisions.json, drafted on the review
page): op accept or reject on an Activity line (target xact_id, optionally one entry_id for one link) or on a
no-Activity section line (target no_activity_section). A decided link gets ct:ReviewStatus-accepted or -rejected and a
ct:Review (prov:Activity) naming the reviewer, time and reason.
An Activity is auto-accepted when every link to it was made by program (name match, SoA note, name rule 1.0.0) or is
an AI proposal confirmed by the program check below, and every linked detail passes the evidence check (all quotes
on text pages found in the transcript or soa-tables, all items found, every quote on an image page found in soa-tables
or confirmed verbatim from the page image by image_quote_check.py).
Program check of an AI link (words: letters and digits, lower case, without STOP words):
  - item scope: every linked item's head is in the Activity name, or the Activity name is in the linked items;
  - whole scope: the detail label (or its head before '(') is in the Activity name, or the Activity name is in the
    label and items, or the label's initials stand for the rest (ADA = Anti-Drug-Antibodies);
  - a panel linked to a generic laboratory Activity (name only of GENERIC words, e.g. "Clinical laboratory tests").
Spot check: about 1 in 20 auto-accepted Activities (sha256 of protocol + Activity IRI, first byte below 13) are marked
spot_check = yes for the reviewer, to measure whether the auto-accept rules hold.
"""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
OA = Namespace("http://www.w3.org/ns/oa#")
BY = {"name match": "nameMatch", "SoA note": "soaNote", "name rule 1.0.0": "nameRule", "AI": "aiProposal"}


STOP = {"and", "or", "of", "the", "for", "in", "at", "to", "a", "an", "with", "by", "on", "if", "tests", "test", "lab",
        "labs", "laboratory", "sample", "samples", "other", "panel", "cl", "assessment", "assessments"}
GENERIC = {"clinical", "safety", "central", "local", "routine", "evaluations", "evaluation"}


def words(s):
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in STOP and len(w) > 1}


def head(s):
    return re.split(r"[(,;]", s, maxsplit=1)[0]


def initials(s):
    ws = re.findall(r"[A-Za-z]+", s or "")
    return {"".join(w[0] for w in ws[i:j]).lower() for i in range(len(ws)) for j in range(i + 2, min(len(ws), i + 6) + 1)}


def program_check(e, link):
    """Which program check confirms an AI link, or None."""
    name = words(link["activity_name"])
    if not name:
        return None
    if link["scope"] == "items":
        its = [e["items"][k - 1]["item"] for k in link["items"]]
        if all(words(head(i)) and words(head(i)) <= name for i in its):
            return "items in activity name"
        if name <= set().union(*[words(i) for i in its]):
            return "activity name in items"
        return None
    label = words(e["label"])
    if (label and label <= name) or (words(head(e["label"])) and words(head(e["label"])) <= name):
        return "label in activity name"
    if name <= set().union(label, *[words(i["item"]) for i in e["items"]]):
        return "activity name in detail"
    if e["kind"] == "panels" and name <= GENERIC:
        return "generic laboratory activity"
    ini = initials(e["label"])
    rest = {t for t in name if t not in ini}
    if rest != name and rest <= label:
        return "label initials in activity name"
    return None


def quote_status(q):
    return ("found" if q["found"] else "foundInSoaTables" if q["found_in_soa_tables"] else
            "foundOnPageImage" if q.get("found_on_page_image") else "imagePage" if q["image_page"] else
            "foundOnOtherPage" if q["found_on_other_page"] else "notFound")


def item_status(it):
    return ("found" if it["elements"] else "foundInSoaTables" if it["elements_soa_tables"] else
            "foundOnPageImage" if it.get("found_on_page_image") else "notFound")


def evidence_ok(e):
    c = e["checks"]
    return (c["quotes_found"] == c["quotes_on_text_pages"] and c["items_covered"] == c["items_total"]
            and c["quotes_on_image_pages"] == 0)


def main():
    align_p, link_p, image_p, decisions_p, producer, out_dir = sys.argv[1:7]
    al = json.loads(Path(align_p).read_text())
    lk = json.loads(Path(link_p).read_text())
    ic = json.loads(Path(image_p).read_text())
    dec = json.loads(Path(decisions_p).read_text())
    assert dec["schema_name"] == "activity-review-decisions" and dec["protocol_id"] == al["protocol_id"]
    ents0 = {e["entry_id"]: e for e in al["entries"]}
    for c in ic["checks"]:
        e = ents0[c["entry_id"]]
        if c["verdict"] != "verbatim":
            continue
        if c["what"] == "quote":
            e["quotes"][c["index"]]["found_on_page_image"] = True
            e["checks"]["quotes_on_image_pages"] -= 1
        elif not e["items"][c["index"]].get("found_on_page_image"):
            e["items"][c["index"]]["found_on_page_image"] = True
            e["items"][c["index"]]["covered"] = True
            e["checks"]["items_covered"] += 1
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
    if ic["checks"]:
        g.add((run, CT.imageCheckModel, Literal(ic["model"])))
        g.add((run, CT.imageCheckPromptSha256, Literal(ic["prompt_sha256"])))
        for rid in sorted({c["request_id"] for c in ic["checks"]}):
            g.add((run, CT.imageCheckRequestId, Literal(rid)))
    for name, inp in al["inputs"].items():
        u = URIRef(f"{base}/input/{name}")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(inp["sha256"])))

    by_target = {}
    for d in dec["decisions"]:
        if d["op"] == "link":
            continue  # a link the reviewer adds: reviewer_links.py
        t = d["target"]
        key = ("section", t["no_activity_section"]) if "no_activity_section" in t else ("act", t["xact_id"], t.get("entry_id"))
        assert d["op"] in ("accept", "reject") and key not in by_target, d["id"]
        by_target[key] = d

    def review_node(d):
        rv = URIRef(f"{base}/review/{d['id']}")
        g.add((rv, RDF.type, CT.Review))
        g.add((rv, RDF.type, PROV.Activity))
        g.add((rv, PROV.wasAssociatedWith, URIRef(d["by"])))
        g.add((rv, PROV.endedAtTime, Literal(d["at"], datatype=XSD.dateTime)))
        g.add((rv, CT.reviewOp, CT["ReviewOp-" + d["op"]]))
        if d.get("reason"):
            g.add((rv, CT.reason, Literal(d["reason"])))
        return rv

    # links per Activity: (entry_id, by, scope, items, basis_found)
    per_act = {}
    no_act = []
    for e in al["entries"]:
        for l in e["program_links"]:
            per_act.setdefault(l["xact_id"], []).append((e["entry_id"], l["by"], "whole", [], True, None))
        a = ai.get(e["entry_id"])
        if a:
            # one link per entry and Activity: the AI can give two (eg FSH by item name, LH + estradiol by SoA note)
            merged = {}
            for l in a["links"]:
                if l["id_ok"] and l["items_ok"]:
                    m = merged.get(l["xact_id"])
                    if m is None:
                        merged[l["xact_id"]] = dict(l, items=list(l["items"]))
                    elif "whole" in (m["scope"], l["scope"]):
                        m.update(scope="whole", items=[], basis_found=m["basis_found"] and l["basis_found"])
                    else:
                        m.update(items=sorted(set(m["items"]) | set(l["items"])),
                                 basis_found=m["basis_found"] and l["basis_found"])
            for l in merged.values():
                per_act.setdefault(l["xact_id"], []).append(
                    (e["entry_id"], "AI", l["scope"], l["items"], l["basis_found"], program_check(e, l)))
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
            st = quote_status(q)
            g.add((sel, CT.evidenceStatus, CT["EvidenceStatus-" + st]))
            for b in (q["found"] or {}).get("elements", []):
                g.add((sel, CT.foundIn, URIRef(b)))
            gt.add((sel, CT.text, Literal(q["quote"])))
        for k, it in enumerate(e["items"], start=1):
            iu = URIRef(f"{en}/item/{k}")
            g.add((en, CT.hasItem, iu))
            g.add((iu, RDF.type, CT.DetailItem))
            g.add((iu, CT.position, Literal(k)))
            g.add((iu, CT.evidenceStatus, CT["EvidenceStatus-" + item_status(it)]))
            for b in it["elements"]:
                g.add((iu, CT.foundIn, URIRef(b)))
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
    jrows = []
    for x in sorted(per_act, key=lambda x: x):
        act = acts[x]
        local = act["iri"].rsplit("/", 1)[1]
        all_program = all(by != "AI" or chk for _, by, _, _, _, chk in per_act[x])
        ev_ok = all(evidence_ok(ents[eid]) for eid, *_ in per_act[x])
        basis_ok = all(bf for *_, bf, _ in per_act[x])
        auto = all_program and ev_ok and basis_ok
        details = []
        why = set()
        decided = []
        links = []
        for eid, by, scope, items, bf, chk in per_act[x]:
            e = ents[eid]
            lnk = URIRef(f"{base}/{eid}/activity/{local}")
            g.add((URIRef(f"{base}/{eid}"), CT.forActivityLink, lnk))
            g.add((lnk, RDF.type, CT.ActivityLink))
            g.add((lnk, CT.activity, URIRef(act["iri"])))
            g.add((lnk, CT.activityQualifiedKey, Literal(act["qualified_key"])))
            g.add((lnk, CT.linkBy, CT["LinkBy-" + BY[by]]))
            g.add((lnk, CT.scope, CT["Scope-" + scope]))
            if chk:
                g.add((lnk, CT.programCheck, Literal(chk)))
            for k in items:
                g.add((lnk, CT.item, URIRef(f"{base}/{eid}/item/{k}")))
            d = by_target.get(("act", x, eid)) or by_target.get(("act", x, None))
            if d:
                g.add((lnk, CT.reviewStatus, CT["ReviewStatus-" + ("accepted" if d["op"] == "accept" else "rejected")]))
                g.add((lnk, CT.review, review_node(d)))
                decided.append((eid, d))
            else:
                g.add((lnk, CT.reviewStatus, CT["ReviewStatus-" + ("autoAccepted" if auto else "toReview")]))
            links.append({"entry_id": eid, "by": by, "scope": scope, "items": items, "basis_found": bf,
                          "program_check": chk, "decision": d["id"] if d else ""})
            n = len(items) if scope == "items" else len(e["items"])
            what = f"{e['kind']}: {e['label']}" + (f" ({n} item{'s' if n != 1 else ''})" if e["items"] else "")
            if scope == "items":
                what += " -> " + ", ".join(e["items"][k - 1]["item"] for k in items)
            details.append(f"{what} [{by}" + (f", checked: {chk}]" if chk else "]"))
            if by == "AI" and not chk:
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
        ops = {d["op"] for _, d in decided}
        status = ("auto-accepted" if auto else "to review") if not decided else (
            "rejected" if ops == {"reject"} and len(decided) == len(per_act[x]) else
            "accepted" if ops == {"accept"} and len(decided) == len(per_act[x]) else "partly decided")
        jrows.append({"kind": "activity", "xact_id": x, "activity": act["name"], "iri": act["iri"], "status": status,
                      "auto": auto, "why_review": sorted(why), "links": links,
                      "spot_check": auto and hashlib.sha256(f"{pid} {act['iri']}".encode()).digest()[0] < 13})
        rows.append({"protocol": pid, "activity": act["name"], "activity_iri_local": local, "xact_id": x,
                     "status": status, "why_review": "; ".join(sorted(why)),
                     "spot_check": "yes" if auto and hashlib.sha256(f"{pid} {act['iri']}".encode()).digest()[0] < 13
                     else "",
                     "details": " || ".join(details), "decision": "", "note": ""})
    groups = {}
    for e, a in no_act:
        sec = f"{e['sections'][0]['identifier']} {e['sections'][0]['title']}".strip() if e["sections"] else "(no section)"
        groups.setdefault(sec, []).append((e, a))
    for sec, members in groups.items():
        kinds = sorted({a["no_activity_kind"] for _, a in members})
        d = by_target.get(("section", sec))
        if d:
            rv = review_node(d)
            for e, _ in members:
                en = URIRef(f"{base}/{e['entry_id']}")
                g.add((en, CT.reviewStatus, CT["ReviewStatus-" + ("accepted" if d["op"] == "accept" else "rejected")]))
                g.add((en, CT.review, rv))
        status = "to review" if not d else ("accepted" if d["op"] == "accept" else "rejected")
        if not d:
            for e, _ in members:
                g.add((URIRef(f"{base}/{e['entry_id']}"), CT.reviewStatus, CT["ReviewStatus-toReview"]))
        jrows.append({"kind": "no_activity", "section": sec, "status": status, "kinds": kinds,
                      "entry_ids": [e["entry_id"] for e, _ in members],
                      "ai_reasons": {e["entry_id"]: a["reason"] for e, a in members}, "decision": d["id"] if d else ""})
        rows.append({"protocol": pid, "activity": "(no Activity)", "activity_iri_local": "", "xact_id": "",
                     "status": status, "why_review": "no activity: " + ", ".join(kinds), "spot_check": "",
                     "details": f"section: {sec} | " + " || ".join(
                         f"{e['kind']}: {e['label']} | AI: {a['reason']}" for e, a in members),
                     "decision": "", "note": ""})

    # an entry with no Activity link and no review status (cross references with no program link; AI links that
    # failed their checks) is still an AI reading: it is to review (promise 6)
    for e in al["entries"]:
        en = URIRef(f"{base}/{e['entry_id']}")
        if (en, CT.forActivityLink, None) not in g and (en, CT.reviewStatus, None) not in g:
            g.add((en, CT.reviewStatus, CT["ReviewStatus-toReview"]))

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pub.serialize(out / f"{pid}_activity_details.trig", format="trig")
    with open(out / f"{pid}_activity_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    used = {eid for r in jrows for eid in ([l["entry_id"] for l in r.get("links", [])] + r.get("entry_ids", []))}
    review = {"schema_name": "activity-details-view", "schema_version": "1.0",
              "protocol_id": pid, "file_iri": file_iri, "graph": base, "producer_commit": producer,
              "decisions_file": f"{pid}_activity_review_decisions.json", "decisions": dec["decisions"], "rows": jrows,
              "entries": {e["entry_id"]: {
                  "kind": e["kind"], "label": e["label"], "pages": e["pages"], "attrs": e["attrs"],
                  "sections": [f"{d['identifier']} {d['title']}".strip() for d in e["sections"]],
                  "quotes": [{"page": q["page"], "quote": q["quote"], "status": quote_status(q)} for q in e["quotes"]],
                  "items": [{"item": it["item"], "status": item_status(it)} for it in e["items"]],
                  "ai_reason": (ai.get(e["entry_id"]) or {}).get("reason", "")}
                  for e in al["entries"] if e["entry_id"] in used}}
    (out / f"{pid}_activity_review.json").write_text(json.dumps(review, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
