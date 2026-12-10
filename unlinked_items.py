"""Activity details, review lines for detail items that no Activity link covers.

Usage: python3 unlinked_items.py VIEW_JSON ACTIVITY_DETAILS_TRIG DECISIONS_JSON OUT_DIR

A detail entry linked to an Activity by scope items (eg Hemoglobin A1C of "Other Tests (Visit 1 only)") can leave other
items of the same entry linked to no Activity (Folate, Vitamin B12, Syphilis screening). activity_write.py makes a
no-Activity line only for entries with no link at all, so these items were in no review line. This step adds one
no-Activity line per section for them: kind no_activity, kinds ["items not linked"], section "<section> (items not
linked)" (its own decision target, so a decision on the section's no-Activity line does not cover them), items
{entry_id: [item positions from 1]}. An item counts as covered by a link with scope whole or naming it, unless a
decision rejected that link. Section-link entries (eligibility_criterion, objective_endpoint, safety_passage) have no
items and are skipped.
Decision (sidecar, target no_activity_section = the line's section): the uncovered items get ct:reviewStatus accepted
or rejected and ct:review. The graph is written only when such a decision exists; otherwise it is left as it is.
Writes {pid}_activity_review.json (schema activity-details-view 1.0; activity_review_page.py adds the highlight boxes)
and, when decided, {pid}_activity_details.trig. Earlier lines and triples of this step are replaced.
"""
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import PROV, RDF, XSD

from activity_write import CT

KIND = "items not linked"
SECTION_KINDS = ("eligibility_criterion", "objective_endpoint", "safety_passage")


def main():
    view_p, trig_p, dec_p, out_dir = sys.argv[1:5]
    view = json.loads(Path(view_p).read_text())
    dec = json.loads(Path(dec_p).read_text())
    pid = view["protocol_id"]
    assert dec["protocol_id"] == pid, (dec["protocol_id"], pid)
    ops = {d["id"]: d["op"] for d in dec["decisions"]}
    by_section = {d["target"]["no_activity_section"]: d for d in dec["decisions"] if "no_activity_section" in d["target"]}

    view["rows"] = [r for r in view["rows"] if not (r["kind"] == "no_activity" and r["kinds"] == [KIND])]
    covered = {}
    for r in view["rows"]:
        for l in r.get("links", []):
            e = view["entries"][l["entry_id"]]
            if e["kind"] in SECTION_KINDS or not e["items"] or ops.get(l["decision"]) == "reject":
                continue
            ks = range(1, len(e["items"]) + 1) if l["scope"] == "whole" else l["items"]
            covered.setdefault(l["entry_id"], set()).update(ks)
    groups = {}
    for eid in sorted(covered):
        e = view["entries"][eid]
        left = [k for k in range(1, len(e["items"]) + 1) if k not in covered[eid]]
        if left:
            sec = (e["sections"][0] if e["sections"] else "(no section)") + " (items not linked)"
            groups.setdefault(sec, []).append((eid, left))

    base = view["graph"]
    ds = Dataset()
    ds.parse(trig_p, format="trig")
    g = ds.graph(URIRef(base))
    write_graph = False
    for sec, members in groups.items():
        d = by_section.get(sec)
        for eid, left in members:
            for k in left:
                iu = URIRef(f"{base}/{eid}/item/{k}")
                assert (URIRef(f"{base}/{eid}"), CT.hasItem, iu) in g, iu
                for p in (CT.reviewStatus, CT.review):
                    if (iu, p, None) in g:
                        g.remove((iu, p, None))
                        write_graph = True
        if d:
            assert d["op"] in ("accept", "reject"), d["id"]
            rv = URIRef(f"{base}/review/{d['id']}")
            g.add((rv, RDF.type, CT.Review))
            g.add((rv, RDF.type, PROV.Activity))
            g.add((rv, PROV.wasAssociatedWith, URIRef(d["by"])))
            g.add((rv, PROV.endedAtTime, Literal(d["at"], datatype=XSD.dateTime)))
            g.add((rv, CT.reviewOp, CT["ReviewOp-" + d["op"]]))
            if d.get("reason"):
                g.add((rv, CT.reason, Literal(d["reason"])))
            for eid, left in members:
                for k in left:
                    iu = URIRef(f"{base}/{eid}/item/{k}")
                    g.add((iu, CT.reviewStatus, CT["ReviewStatus-" + ("accepted" if d["op"] == "accept" else "rejected")]))
                    g.add((iu, CT.review, rv))
            write_graph = True
        status = "to review" if not d else ("accepted" if d["op"] == "accept" else "rejected")
        reasons = {}
        for eid, left in members:
            e = view["entries"][eid]
            reasons[eid] = ("Items linked to no Activity: " + "; ".join(e["items"][k - 1]["item"] for k in left) + "."
                            + (f" AI: {e['ai_reason']}" if e.get("ai_reason") else ""))
        view["rows"].append({"kind": "no_activity", "section": sec, "status": status, "kinds": [KIND],
                             "entry_ids": [eid for eid, _ in members], "items": dict(members),
                             "ai_reasons": reasons, "decision": d["id"] if d else ""})

    view["schema_version"] = "1.0"
    view.pop("boxes", None)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{pid}_activity_review.json").write_text(json.dumps(view, indent=1, ensure_ascii=False))
    if write_graph:
        ds.serialize(out / f"{pid}_activity_details.trig", format="trig")
    print(pid, "lines", len(groups), "entries", sum(len(m) for m in groups.values()),
          "items", sum(len(l) for m in groups.values() for _, l in m), "graph written" if write_graph else "")


if __name__ == "__main__":
    main()
