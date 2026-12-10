"""Activity details, links the reviewer adds: decision op "link" in the decisions sidecar.

Usage: python3 reviewer_links.py VIEW_JSON ACTIVITY_DETAILS_TRIG DECISIONS_JSON CONSOLIDATED_JSON FACTS_TRIG OUT_DIR

A decision {"op": "link", "target": {"xact_id", "entry_id"}, "items": [item positions from 1, or [] for the whole
entry], "reason", "by", "at"} links a detail entry to an SoA Activity that no program or AI link names (eg CDISC_Pilot
"Thyroid Function Test (Visit 1 only)" to "Laboratory (Chem/Hemat):", read from the Visit 1 X and the table title
"Laboratory Tests Performed at Admission (Visit 1)"). Accept and reject decide links that exist; link adds one.
Graph: an ct:ActivityLink as activity_write.py writes it (same IRI {graph}/{entry}/activity/{Activity local name}),
ct:linkBy ct:LinkBy-reviewer, ct:reviewStatus accepted, ct:review = a ct:Review with ct:reviewOp ct:ReviewOp-link.
A whole-entry link to an entry placed at no Activity takes away its ct:noScheduledActivity and the status of that
no-Activity decision (the earlier ct:Review node stays as a record).
View JSON: the link in the Activity's line (a new line when the Activity has none), by "reviewer"; the entry leaves
its no-Activity line (the line goes when empty). Fails when the link exists already (decide it with accept instead).
Run before unlinked_items.py, which then counts the items as covered.
Writes {pid}_activity_details.trig and {pid}_activity_review.json (schema activity-details-view 1.0;
activity_review_page.py adds the highlight boxes). Idempotent.
"""
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import PROV, RDF, XSD

from activity_write import CT
from lab_align import activity_iris


def main():
    view_p, trig_p, dec_p, cons_p, facts_p, out_dir = sys.argv[1:7]
    view = json.loads(Path(view_p).read_text())
    dec = json.loads(Path(dec_p).read_text())
    pid = view["protocol_id"]
    assert dec["protocol_id"] == pid, (dec["protocol_id"], pid)
    acts = activity_iris(cons_p, facts_p)
    base = view["graph"]
    ds = Dataset()
    ds.parse(trig_p, format="trig")
    g = ds.graph(URIRef(base))

    n = 0
    for d in dec["decisions"]:
        if d["op"] != "link":
            continue
        x, eid, items = d["target"]["xact_id"], d["target"]["entry_id"], d["items"]
        e = view["entries"][eid]
        assert all(1 <= k <= len(e["items"]) for k in items), (d["id"], items)
        act = acts[x]
        local = act["iri"].rsplit("/", 1)[1]
        en = URIRef(f"{base}/{eid}")
        lnk = URIRef(f"{base}/{eid}/activity/{local}")
        rv = URIRef(f"{base}/review/{d['id']}")
        if (lnk, CT.review, rv) not in g:
            assert (lnk, RDF.type, CT.ActivityLink) not in g, f"{d['id']}: link exists, decide it with accept"
            g.add((rv, RDF.type, CT.Review))
            g.add((rv, RDF.type, PROV.Activity))
            g.add((rv, PROV.wasAssociatedWith, URIRef(d["by"])))
            g.add((rv, PROV.endedAtTime, Literal(d["at"], datatype=XSD.dateTime)))
            g.add((rv, CT.reviewOp, CT["ReviewOp-link"]))
            if d.get("reason"):
                g.add((rv, CT.reason, Literal(d["reason"])))
            g.add((en, CT.forActivityLink, lnk))
            g.add((lnk, RDF.type, CT.ActivityLink))
            g.add((lnk, CT.activity, URIRef(act["iri"])))
            g.add((lnk, CT.activityQualifiedKey, Literal(act["qualified_key"])))
            g.add((lnk, CT.linkBy, CT["LinkBy-reviewer"]))
            g.add((lnk, CT.scope, CT["Scope-" + ("items" if items else "whole")]))
            for k in items:
                g.add((lnk, CT.item, URIRef(f"{base}/{eid}/item/{k}")))
            g.add((lnk, CT.reviewStatus, CT["ReviewStatus-accepted"]))
            g.add((lnk, CT.review, rv))
            if not items:
                for p in (CT.noScheduledActivity, CT.reviewStatus, CT.review):
                    g.remove((en, p, None))
            n += 1

        row = next((r for r in view["rows"] if r["kind"] == "activity" and r["xact_id"] == x), None)
        if row is None:
            row = {"kind": "activity", "xact_id": x, "activity": act["name"], "iri": act["iri"], "status": "accepted",
                   "auto": False, "why_review": [], "links": [], "spot_check": False}
            view["rows"].append(row)
        if not any(l["decision"] == d["id"] for l in row["links"]):
            assert not any(l["entry_id"] == eid for l in row["links"]), f"{d['id']}: link exists, decide it with accept"
            row["links"].append({"entry_id": eid, "by": "reviewer", "scope": "items" if items else "whole",
                                 "items": items, "basis_found": True, "program_check": None, "decision": d["id"]})
        if not items:
            for r in view["rows"]:
                if r["kind"] == "no_activity" and eid in r["entry_ids"] and not r.get("items"):
                    r["entry_ids"].remove(eid)
                    r["ai_reasons"].pop(eid, None)
            view["rows"] = [r for r in view["rows"] if r["kind"] != "no_activity" or r["entry_ids"]]

    view["decisions"] = dec["decisions"]
    view["schema_version"] = "1.0"
    view.pop("boxes", None)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{pid}_activity_review.json").write_text(json.dumps(view, indent=1, ensure_ascii=False))
    ds.serialize(out / f"{pid}_activity_details.trig", format="trig")
    print(pid, "links added", n)


if __name__ == "__main__":
    main()
