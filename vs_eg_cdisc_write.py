"""Vital signs and ECG links to CDISC, step 2: write one TriG per protocol. Companion of lab_cdisc_write.py.

Usage: python3 vs_eg_cdisc_write.py MATCH_JSON CDISC_FOR_ALL_COMMIT PRODUCER_COMMIT OUT_DIR

Writes {pid}_vs_eg_cdisc_links.trig with one oa:Annotation (ct:CdiscLink) per measurement item and VS / EG test term
(status autoAccepted or toReview; unmatched texts are left out; the blood pressure rule gives two links for one item):
  oa:hasTarget              the Activity details item
  oa:hasBody                the NCIt concept of the VS / EG test term (as the lab links, Kerstin D1)
  ct:cdiscTerm              the VSTESTCD / EGTESTCD term row in cdisc-for-all
  ct:alternativeCdiscTerm   other term rows the rule left open (other ECG modes; EGHRMN for heart rate in an ECG)
  ct:datasetSpecialization  the COSMoS Dataset Specialization (cosmos-model SDTMGroup), when one was chosen
  ct:forActivity            each Activity the detail links to (links not rejected in review)
  ct:matchRule, ct:matchedText, ct:matchedColumn, ct:specializationRule, ct:reviewStatus (set by rule)
Graph PROV: rule version, producer commit, cdisc-for-all commit and pin, inputs. No AI step.
"""
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
OA = Namespace("http://www.w3.org/ns/oa#")
NCIT = Namespace("http://ncicb.nci.nih.gov/xml/owl/EVS/Thesaurus.owl#")
DSS = "https://kerfors.github.io/cdisc-for-all/id/cosmos/cdisc_sdtm_dataset_specializations_latest/"
RULE = {"ct_full": "ctFull", "ct_main": "ctMain", "ct_paren": "ctParen",
        "ncit_full": "ncitFull", "ncit_main": "ncitMain", "ncit_paren": "ncitParen",
        "egmode_full": "egModeFull", "egmode_main": "egModeMain", "egmode_paren": "egModeParen",
        "bp_rule": "bloodPressure"}


def main():
    m = json.load(open(sys.argv[1]))
    c4a_commit, producer, out_dir = sys.argv[2], sys.argv[3], Path(sys.argv[4])
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in m["protocols"]:
        links = [l for l in p["links"] if l["status"] != "noMatch" and l.get("code")]
        if not links:
            print(p["protocol_id"], "no links")
            continue
        file_iri = links[0]["detail"].split("/activity-details-v1/")[0]
        base = file_iri + "/vs-eg-cdisc-links-v1"
        G = URIRef(base)
        ds = Dataset()
        for k, v in (("ct", CT), ("oa", OA), ("prov", PROV), ("dct", DCTERMS), ("ncit", NCIT)):
            ds.bind(k, v)
        g = ds.graph(G)
        run = URIRef(base + "/run")
        g.add((G, RDF.type, CT.CdiscLinks))
        g.add((G, CT.aboutFile, URIRef(file_iri)))
        g.add((G, PROV.wasGeneratedBy, run))
        g.add((run, RDF.type, PROV.Activity))
        g.add((run, CT.ruleVersion, Literal(m["rule_version"])))
        g.add((run, CT.producerCommit, Literal(producer)))
        g.add((run, CT.cdiscForAllCommit, Literal(c4a_commit)))
        g.add((run, CT.cdiscForAllPin, Literal(m["cdisc_for_all_pin"])))
        for name, h in [("activity-details", p["details_sha256"])] + sorted(m["inputs"].items()):
            u = URIRef(f"{base}/input/{name}")
            g.add((run, PROV.used, u))
            g.add((u, CT.sha256, Literal(h)))
        for i, l in enumerate(links, start=1):
            a = URIRef(f"{base}/l-{i:04d}")
            g.add((a, RDF.type, OA.Annotation))
            g.add((a, RDF.type, CT.CdiscLink))
            g.add((a, DCTERMS.isPartOf, G))
            g.add((a, OA.motivatedBy, OA.identifying))
            g.add((a, OA.hasTarget, URIRef(l["target"])))
            g.add((a, OA.hasBody, NCIT[l["code"]]))
            g.add((a, CT.cdiscTerm, URIRef(l["cdisc_term"])))
            for alt in l["alternatives"]:
                g.add((a, CT.alternativeCdiscTerm, URIRef(alt["cdisc_term"])))
            if l["specialization"]:
                g.add((a, CT.datasetSpecialization, URIRef(DSS + l["domain"] + "/" + l["specialization"])))
            for act in l["activities"]:
                g.add((a, CT.forActivity, URIRef(act)))
            g.add((a, CT.matchedText, Literal(l["matched"])))
            g.add((a, CT.matchRule, CT["CdiscMatch-" + RULE[l["tier"]]]))
            for c in l["cols"]:
                g.add((a, CT.matchedColumn, Literal(c)))
            if l["specialization_rule"]:
                g.add((a, CT.specializationRule, Literal(l["specialization_rule"])))
            g.add((a, CT.reviewStatus, CT["ReviewStatus-" + l["status"]]))
        out = out_dir / f"{p['protocol_id']}_vs_eg_cdisc_links.trig"
        ds.serialize(destination=str(out), format="trig")
        print(p["protocol_id"], len(links), "links")


if __name__ == "__main__":
    main()
