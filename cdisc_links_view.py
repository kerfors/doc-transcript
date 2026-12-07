"""CDISC links, view JSON: one {pid}_{kind}_cdisc_links.json per link graph, resolved at the cdisc-for-all pin, for the
review page and the soa-tables SoA side panel (schema cdisc-links-view 1.0). Reads the match JSON and the written
TriG; each link IRI is checked against the TriG (same target and term row), so the JSON says what the graph says.

Usage: python3 cdisc_links_view.py KIND MATCH_JSON CHECK_JSON TRIG_DIR CDISC_FOR_ALL_DIR CDISC_FOR_ALL_COMMIT
           PRODUCER_COMMIT OUT_DIR [PROPOSALS_JSON]

KIND        lab (lab_cdisc_match.py / lab_cdisc_write.py) or vs_eg (vs_eg_cdisc_match.py / vs_eg_cdisc_write.py)
CHECK_JSON  lab_cdisc_check.py output, or - when there is none (vs_eg)
PROPOSALS_JSON  lab only: the lab_cdisc_propose.py output the TriG was written with (same link order as
            lab_cdisc_write.py)
TRIG_DIR    the folder with the written {pid}_{kind}_cdisc_links.trig (its ct:producerCommit -> graph_producer_commit;
            PRODUCER_COMMIT = the commit of this script)

Per link: link, target, detail, activities, activity_names, detail_label, item_text, domain, test {testcd, test_name,
nci_code, cdisc_term}, specialization {id, iri, short_name, specimen, method, unit, unit_options} or null,
specialization_options (every Specialization COSMoS has for the test: id, short_name, specimen, method), alternatives,
match_rule, matched_text, specialization_rule, review_status, proposal {confidence, reason} or null, check {test_verdict, specialization_verdict, reason}
or null. unit = the Specialization's --STRESU (assigned value or value list as given); unit_options = --ORRESU.
"""
import json
import re
import sys
from pathlib import Path

import pyoxigraph as ox

from lab_cdisc_match import GRAPHS, LEXICON_RQ, PFX, rows
from lab_cdisc_write import lab_links

SCHEMA = "cdisc-links-view 1.0"
TESTCD = {"LB": ("C67154", "C65047"), "VS": ("C67153", "C66741"), "EG": ("C71152", "C71153"),
          "MB": ("C120528", "C120527"), "IS": ("C120526", "C120525")}
DSS = "https://kerfors.github.io/cdisc-for-all/id/cosmos/cdisc_sdtm_dataset_specializations_latest/"
DSS_RQ = PFX + """SELECT ?d ?vlm ?short ?var ?val WHERE {
  ?t ds:domain ?d ; ds:sdtm_variable ?tc ; ds:vlm_group_id ?vlm ; ds:short_name ?short .
  FILTER(?d IN ("LB", "VS", "EG") && ?tc = CONCAT(?d, "TESTCD"))
  OPTIONAL { ?s ds:domain ?d ; ds:vlm_group_id ?vlm ; ds:sdtm_variable ?var .
             FILTER(?var IN (CONCAT(?d, "SPEC"), CONCAT(?d, "METHOD"), CONCAT(?d, "STRESU"), CONCAT(?d, "ORRESU")))
             OPTIONAL { ?s ds:assigned_value ?a } OPTIONAL { ?s ds:value_list ?v } BIND(COALESCE(?a, ?v) AS ?val) }
}"""
LINK_RQ = """PREFIX ct: <https://kerfors.github.io/doc-transcript/id/terms/>
PREFIX oa: <http://www.w3.org/ns/oa#>
SELECT ?a ?target ?term WHERE { ?a a ct:CdiscLink ; oa:hasTarget ?target ; ct:cdiscTerm ?term }"""
RUN_RQ = """PREFIX ct: <https://kerfors.github.io/doc-transcript/id/terms/>
SELECT ?c WHERE { ?run ct:producerCommit ?c }"""


def main():
    kind, match_p, check_p, trig_dir, c4a = sys.argv[1], sys.argv[2], sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5])
    c4a_commit, producer, out_dir = sys.argv[6], sys.argv[7], Path(sys.argv[8])
    pr = json.load(open(sys.argv[9])) if len(sys.argv) > 9 else None
    if kind not in ("lab", "vs_eg"):
        raise SystemExit("KIND must be lab or vs_eg")
    m = json.load(open(match_p))
    ck = json.load(open(check_p)) if check_p != "-" else {"verdicts": {}}
    store = ox.Store()
    for g, f in GRAPHS.items():
        store.bulk_load(path=str(c4a / f), format=ox.RdfFormat.TURTLE,
                        to_graph=ox.NamedNode(f"https://kerfors.github.io/cdisc-for-all/graph/{g}"))
    testcd, test = {}, {}
    for d, (cl_test, cl_cd) in TESTCD.items():
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl_cd}"')):
            if r["col"] == "CDISC Submission Value":
                testcd[r["code"]] = r["name"]
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl_test}"')):
            if r["col"] == "CDISC Submission Value":
                test[r["code"]] = r["name"]
    dss = {}
    for r in rows(store, DSS_RQ):
        e = dss.setdefault((r["d"], r["vlm"]), {"short_name": r["short"]})
        if r["var"]:
            e[r["var"][2:]] = r["val"]
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in m["protocols"]:
        if kind == "lab":
            links = lab_links(p, pr)
        else:
            links = [l for l in p["links"] if l["status"] != "noMatch" and l.get("code")]
        if not links:
            continue
        trig = trig_dir / f"{p['protocol_id']}_{kind}_cdisc_links.trig"
        ts = ox.Store()
        ts.bulk_load(path=str(trig), format=ox.RdfFormat.TRIG)
        tl = {r["a"]: r for r in rows(ts, LINK_RQ)}
        graph_producer = rows(ts, RUN_RQ)[0]["c"]
        file_iri = links[0]["detail"].split("/activity-details-v1/")[0]
        base = file_iri + ("/lab-cdisc-links-v1" if kind == "lab" else "/vs-eg-cdisc-links-v1")
        if len(tl) != len(links):
            raise SystemExit(f"{trig}: {len(tl)} links in TriG, {len(links)} in match JSON")
        view = []
        for i, l in enumerate(links, start=1):
            a = f"{base}/l-{i:04d}"
            if tl[a]["target"] != l["target"] or tl[a]["term"] != l["cdisc_term"]:
                raise SystemExit(f"{a}: TriG and match JSON differ")
            dom = l.get("domain", "LB") if kind == "lab" else l["domain"]
            sp = None
            if l["specialization"]:
                e = dss[(dom, l["specialization"])]
                sp = {"id": l["specialization"], "iri": DSS + dom + "/" + l["specialization"],
                      "short_name": e["short_name"], "specimen": e.get("SPEC"), "method": e.get("METHOD"),
                      "unit": e.get("STRESU"), "unit_options": e.get("ORRESU")}
            v = ck["verdicts"].get(l["target"]) if kind == "lab" else None
            view.append({
                "link": a, "target": l["target"], "detail": l["detail"], "activities": l["activities"],
                "activity_names": l["activity_names"],
                "detail_label": l["panel"], "item_text": l["text"], "domain": dom,
                "test": {"testcd": testcd.get(l["code"]), "test_name": test.get(l["code"]), "nci_code": l["code"],
                         "cdisc_term": l["cdisc_term"]},
                "specialization": sp,
                "specialization_options": [dict(id=c, short_name=dss[(dom, c)]["short_name"],
                                                specimen=dss[(dom, c)].get("SPEC"), method=dss[(dom, c)].get("METHOD"))
                                           for c in l.get("candidates", []) if (dom, c) in dss],
                "alternatives": [{"testcd": testcd.get(x["code"]), "test_name": test.get(x["code"]),
                                  "nci_code": x["code"]} for x in l.get("alternatives", [])],
                "match_rule": l["tier"], "matched_text": l["matched"],
                "specialization_rule": l["specialization_rule"], "review_status": l["status"],
                "proposal": ({"confidence": l["confidence"], "reason": l["proposal_reason"]}
                             if l.get("confidence") else None),
                "check": ({"test_verdict": v["test_verdict"], "specialization_verdict": v["specialization_verdict"],
                           "reason": v["reason"]} if v else None)})
        doc = {"schema": SCHEMA, "protocol_id": p["protocol_id"], "graph": base, "rule_version": m["rule_version"],
               "cdisc_for_all_pin": m["cdisc_for_all_pin"], "cdisc_for_all_commit": c4a_commit,
               "graph_producer_commit": graph_producer, "producer_commit": producer, "links": view}
        out = out_dir / f"{p['protocol_id']}_{kind}_cdisc_links.json"
        out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
        print(p["protocol_id"], len(view), "links")


if __name__ == "__main__":
    main()
