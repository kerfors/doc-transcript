"""Section links, step 3: add the links from eligibility criteria, objectives/endpoints and safety text to a protocol's
published Activity details graph and view JSON. Additive: the protocol context entries and their links stay as they
are; earlier section-link triples of the same graph are replaced.

Usage: python3 section_write.py ACTIVITY_DETAILS_TRIG VIEW_JSON SECTION_LINKS_JSON CONSOLIDATED_JSON FACTS_TRIG
                                DECISIONS_JSON PRODUCER_COMMIT OUT_DIR

One detail entry per printed unit (paragraph, list item, table row) with at least one link: kind
eligibility_criterion / objective_endpoint / safety_passage (from the printed headings), label = the section heading,
quotes = the link quotes, found in the unit element (ct:foundIn = the unit's /el/ IRI). Per link:
  - a program candidate (name or item match) confirmed by the AI: ct:LinkBy-candidateConfirmed, ct:programCheck
    "name match" / "item match", auto-accepted when its quote is found;
  - an AI addition: ct:LinkBy-aiProposal, to review; spot check = every addition with basis "clinical knowledge" and
    about 1 in 10 others (sha256 of protocol + entry + Activity, first byte below 26);
  - ct:linkRole measure (the text uses what the Activity measures or asks for it) or mention (only names it);
  - the AI's basis and reason.
AI rejections of candidates make no link; they are listed in the view JSON entry (ai_rejected).
Decisions (sidecar, as for the protocol context links): one on the link (xact_id + entry_id) decides it; one on the
whole Activity line (xact_id only) covers a section link only when made after the section links were generated.
Writes {pid}_activity_details.trig and {pid}_activity_review.json (schema activity-details-view 1.0;
activity_review_page.py adds the highlight boxes for the new quotes).
"""
import datetime
import hashlib
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

from activity_write import CT, OA
from lab_align import activity_iris, quote_hash, sha256_file

KINDS = ("eligibility_criterion", "objective_endpoint", "safety_passage")


def ts(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def main():
    trig_p, view_p, sl_p, cons_p, facts_p, dec_p, producer, out_dir = sys.argv[1:9]
    view = json.loads(Path(view_p).read_text())
    sl = json.loads(Path(sl_p).read_text())
    dec = json.loads(Path(dec_p).read_text())
    pid = view["protocol_id"]
    assert sl["protocol_id"] == pid and dec["protocol_id"] == pid
    acts = activity_iris(cons_p, facts_p)
    file_iri, base = view["file_iri"], view["graph"]
    G = URIRef(base)
    run = URIRef(base + "/section-links-run")

    ds = Dataset()
    ds.parse(trig_p, format="trig")
    g = ds.graph(G)
    old = [t for t in g if str(t[0]).startswith(tuple(f"{base}/{k}-" for k in KINDS)) or t[0] == run
           or t[2] == run or str(t[0]).startswith(base + "/section-review/")]
    for t in old:
        g.remove(t)

    g.add((G, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, CT.producerCommit, Literal(producer)))
    g.add((run, CT.sectionCandidatesRuleVersion, Literal(sl["candidates_rule_version"])))
    g.add((run, CT.sectionLinkModel, Literal(sl["model"])))
    g.add((run, CT.sectionLinkPromptSha256, Literal(sl["prompt_sha256"])))
    g.add((run, PROV.endedAtTime, Literal(sl["generated_at"], datatype=XSD.dateTime)))
    for r in sl["requests"]:
        g.add((run, CT.sectionLinkRequestId, Literal(r["request_id"])))
    for name, p in (("section_links", sl_p), ("consolidated", cons_p), ("facts", facts_p)):
        u = URIRef(f"{base}/section-links-run/input/{name}")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(sha256_file(p))))

    by_link, by_line = {}, {}
    for d in dec["decisions"]:
        if d["op"] == "link":
            continue  # a link the reviewer adds: reviewer_links.py
        t = d["target"]
        if "xact_id" in t and "entry_id" in t:
            by_link[(t["xact_id"], t["entry_id"])] = d
        elif "xact_id" in t:
            by_line[t["xact_id"]] = d
    made = ts(sl["generated_at"])

    def review_node(d):
        rv = URIRef(f"{base}/section-review/{d['id']}")
        g.add((rv, RDF.type, CT.Review))
        g.add((rv, RDF.type, PROV.Activity))
        g.add((rv, PROV.wasAssociatedWith, URIRef(d["by"])))
        g.add((rv, PROV.endedAtTime, Literal(d["at"], datatype=XSD.dateTime)))
        g.add((rv, CT.reviewOp, CT["ReviewOp-" + d["op"]]))
        if d.get("reason"):
            g.add((rv, CT.reason, Literal(d["reason"])))
        return rv

    entries, links = {}, []
    count = {}
    for i, u in enumerate(sl["units"]):
        if "error" in u:
            raise SystemExit(f"section links: {u}")
        kept = [l for l in u["links"] if l["verdict"] != "reject" and l["id_ok"] and l["verdict_ok"]]
        if not kept:
            continue
        count[u["kind"]] = count.get(u["kind"], 0) + 1
        eid = f"{u['kind']}-{count[u['kind']]:03d}"
        en = URIRef(f"{base}/{eid}")
        g.add((en, RDF.type, OA.Annotation))
        g.add((en, RDF.type, CT.ActivityDetailReading))
        g.add((en, OA.motivatedBy, OA.describing))
        g.add((en, DCTERMS.isPartOf, G))
        g.add((en, PROV.wasGeneratedBy, run))
        g.add((en, CT.detailKind, CT["DetailKind-" + u["kind"]]))
        g.add((en, CT.contextPointer, Literal(f"/units/{i}")))
        g.add((en, CT.onPage, URIRef(f"{file_iri}/page/{u['page']}")))
        g.add((en, CT.inSection, URIRef(u["section"])))
        g.add((en, CT.label, Literal(u["heading"])))
        quotes = []
        for l in kept:
            if l["quote"] in [q["quote"] for q in quotes]:
                continue
            j = len(quotes) + 1
            sel = URIRef(f"{en}/quote/{j}")
            g.add((en, OA.hasTarget, sel))
            g.add((sel, RDF.type, CT.QuoteHashSelector))
            g.add((sel, CT.onPage, URIRef(f"{file_iri}/page/{u['page']}")))
            g.add((sel, CT.quoteSha256, Literal(quote_hash(l["quote"]))))
            g.add((sel, CT.evidenceStatus, CT["EvidenceStatus-" + ("found" if l["quote_found"] else "notFound")]))
            if l["quote_found"]:
                g.add((sel, CT.foundIn, URIRef(u["element"])))
            g.add((sel, CT.text, Literal(l["quote"])))
            quotes.append({"page": u["page"], "quote": l["quote"], "status": "found" if l["quote_found"] else "notFound"})
        for l in kept:
            act = acts[l["xact_id"]]
            local = act["iri"].rsplit("/", 1)[1]
            lnk = URIRef(f"{en}/activity/{local}")
            confirmed = l["verdict"] == "confirm"
            g.add((en, CT.forActivityLink, lnk))
            g.add((lnk, RDF.type, CT.ActivityLink))
            g.add((lnk, CT.activity, URIRef(act["iri"])))
            g.add((lnk, CT.activityQualifiedKey, Literal(act["qualified_key"])))
            g.add((lnk, CT.linkBy, CT["LinkBy-" + ("candidateConfirmed" if confirmed else "aiProposal")]))
            g.add((lnk, CT.scope, CT["Scope-whole"]))
            g.add((lnk, CT.linkRole, CT["LinkRole-" + l["scope"]]))
            g.add((lnk, CT.aiBasis, Literal(l["basis"])))
            g.add((lnk, CT.aiReason, Literal(l["reason"])))
            chk = f"{l['candidate_by']} match" if confirmed else None
            if chk:
                g.add((lnk, CT.programCheck, Literal(chk)))
            auto = confirmed and l["quote_found"]
            d = by_link.get((l["xact_id"], eid))
            if d is None and l["xact_id"] in by_line and ts(by_line[l["xact_id"]]["at"]) > made:
                d = by_line[l["xact_id"]]
            if d:
                g.add((lnk, CT.reviewStatus, CT["ReviewStatus-" + ("accepted" if d["op"] == "accept" else "rejected")]))
                g.add((lnk, CT.review, review_node(d)))
            else:
                g.add((lnk, CT.reviewStatus, CT["ReviewStatus-" + ("autoAccepted" if auto else "toReview")]))
            spot = not confirmed and (l["basis"] == "clinical knowledge" or hashlib.sha256(
                f"{pid} {eid} {l['xact_id']}".encode()).digest()[0] < 26)
            links.append({"xact_id": l["xact_id"], "link": {
                "entry_id": eid, "by": "candidate confirmed" if confirmed else "AI", "scope": "whole", "items": [],
                "basis_found": l["quote_found"], "program_check": chk, "decision": d["id"] if d else "",
                "role": l["scope"], "basis": l["basis"], "reason": l["reason"], "spot_check": spot,
                "status": ("accepted" if d["op"] == "accept" else "rejected") if d else
                ("auto-accepted" if auto else "to review")}})
        entries[eid] = {"kind": u["kind"], "label": u["heading"], "pages": [u["page"]], "attrs": {},
                        "sections": [u["heading"]], "quotes": quotes, "items": [], "ai_reason": "",
                        "ai_rejected": [{"xact_id": l["xact_id"], "candidate_by": l["candidate_by"],
                                         "quote": l["quote"], "reason": l["reason"]}
                                        for l in u["links"] if l["verdict"] == "reject"]}

    # view JSON: drop earlier section entries and links, add the new ones
    rows = []
    for r in view["rows"]:
        if r["kind"] == "activity":
            r["links"] = [l for l in r["links"] if not l["entry_id"].startswith(KINDS)]
            r.pop("section_status", None)
            if not r["links"]:
                continue
        rows.append(r)
    view["entries"] = {k: v for k, v in view["entries"].items() if not k.startswith(KINDS)}
    view["entries"].update(entries)
    by_x = {r["xact_id"]: r for r in rows if r["kind"] == "activity"}
    for x in sorted({l["xact_id"] for l in links}):
        new = [l["link"] for l in links if l["xact_id"] == x]
        r = by_x.get(x)
        if r is None:
            r = {"kind": "activity", "xact_id": x, "activity": acts[x]["name"], "iri": acts[x]["iri"],
                 "status": "auto-accepted", "auto": True, "why_review": [], "links": [], "spot_check": False}
            by_x[x] = r
            rows.append(r)
            ctx_status = None
        else:
            ctx_status = r["status"]
        r["links"] += new
        sts = {l["status"] for l in new}
        open_ = "to review" in sts
        r["section_status"] = ("to review" if open_ else "auto-accepted" if sts == {"auto-accepted"} else
                               "rejected" if sts == {"rejected"} else "accepted" if sts <= {"accepted", "auto-accepted"}
                               else "partly decided")
        if open_:
            r["why_review"] = sorted(set(r["why_review"]) | {"AI link from " + l["entry_id"].rsplit("-", 1)[0]
                                                            for l in new if l["status"] == "to review"})
            r["status"] = "to review" if ctx_status in (None, "auto-accepted", "to review") else "partly decided"
            r["auto"] = False
        elif ctx_status is None:
            r["status"] = r["section_status"]
        r["spot_check"] = bool(r.get("spot_check")) or any(l["spot_check"] for l in new if l["status"] == "to review")
    view["rows"] = sorted([r for r in rows if r["kind"] == "activity"], key=lambda r: r["xact_id"]) + \
        [r for r in rows if r["kind"] != "activity"]
    view["schema_version"] = "1.0"
    view.pop("boxes", None)
    view["section_links"] = {"generated_at": sl["generated_at"], "producer_commit": producer,
                             "rule_version": sl["candidates_rule_version"], "model": sl["model"]}

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    one = Dataset()
    for p, ns in ds.namespaces():
        one.bind(p, ns)
    og = one.graph(G)
    for t in g:
        og.add(t)
    one.serialize(out / f"{pid}_activity_details.trig", format="trig")
    (out / f"{pid}_activity_review.json").write_text(json.dumps(view, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
