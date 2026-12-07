"""Lab links to CDISC, step 3: write one TriG per protocol.

Usage: python3 lab_cdisc_write.py MATCH_JSON CHECK_JSON CDISC_FOR_ALL_COMMIT PRODUCER_COMMIT OUT_DIR [PROPOSALS_JSON]

Writes {pid}_lab_cdisc_links.trig with one oa:Annotation (ct:CdiscLink) per analyte text that matched one LB test
term (status autoAccepted or toReview; unmatched and several-code texts are left out):
  oa:hasTarget              the Activity details item (or the detail, for a single-test lab label)
  oa:hasBody                the NCIt concept of the LB test term (NCI's own IRI; stable across pins) (Kerstin D1)
  ct:cdiscTerm              the LBTESTCD term row in cdisc-for-all (the row COSMoS assigned_term points to)
  ct:datasetSpecialization  the COSMoS Dataset Specialization in cdisc-for-all, when one was chosen
  ct:forActivity            each Activity the detail links to (links not rejected in review)
  ct:matchRule, ct:matchedText, ct:matchedColumn, ct:specializationRule, ct:reviewStatus (set by rule)
  ct:checkVerdictTest, ct:checkVerdictSpecialization, ct:checkReason (AI checker, stored as data, not used for status)
Graph PROV: rule version, producer commit, cdisc-for-all commit and pin, checker model / prompt / request ids, inputs.
PROPOSALS_JSON (lab_cdisc_propose.py output, optional; Kerstin 2026-12-07: proposals go into this graph): each
program proposal (MB / IS term) and each AI proposal with a chosen code is added after the rule links as a ct:CdiscLink
with status toReview, match rule otherDomain* or aiProposal, no Dataset Specialization, and for AI proposals
ct:proposalConfidence and ct:proposalReason; the run gets the proposal rule version, model, prompt and request ids.
"""
import hashlib
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
OA = Namespace("http://www.w3.org/ns/oa#")
NCIT = Namespace("http://ncicb.nci.nih.gov/xml/owl/EVS/Thesaurus.owl#")
DSS = "https://kerfors.github.io/cdisc-for-all/id/cosmos/cdisc_sdtm_dataset_specializations_latest/LB/"
RULE = {"ct_full": "ctFull", "ct_main": "ctMain", "ct_paren": "ctParen",
        "ncit_full": "ncitFull", "ncit_main": "ncitMain", "ncit_paren": "ncitParen",
        "otherDomain_ct_full": "otherDomainCtFull", "otherDomain_ct_main": "otherDomainCtMain",
        "otherDomain_ct_paren": "otherDomainCtParen", "otherDomain_ncit_full": "otherDomainNcitFull",
        "otherDomain_ncit_main": "otherDomainNcitMain", "otherDomain_ncit_paren": "otherDomainNcitParen",
        "ai": "aiProposal"}


def lab_links(p, pr):
    """The links of one protocol in graph order: rule links, then proposals (program, then AI) in match order."""
    links = [l for l in p["links"] if l["status"] != "noMatch" and len(l["codes"]) == 1]
    if not pr:
        return links
    rows = {l["target"]: l for l in p["links"] if l["status"] == "noMatch"}
    prop = {x["target"]: dict(x, tier=x["rule"], cols=[]) for x in pr["program_proposals"]
            if x["protocol_id"] == p["protocol_id"]}
    for x in pr["ai"]:
        if x["protocol_id"] == p["protocol_id"] and x.get("code") and x["target"] not in prop:
            prop[x["target"]] = dict(x, tier="ai", matched=x["text"], cols=[])
    for t, l in rows.items():
        if t in prop:
            x = prop[t]
            links.append(dict(l, tier=x["tier"], matched=x["matched"], codes=[x["code"]], cols=x["cols"],
                              code=x["code"], cdisc_term=x["cdisc_term"], domain=x["domain"], specialization=None,
                              specialization_rule=None, candidates=[], status="toReview",
                              confidence=x.get("confidence"), proposal_reason=x.get("reason"),
                              request_id=x.get("request_id")))
    return links


def main():
    m = json.load(open(sys.argv[1]))
    ck = json.load(open(sys.argv[2]))
    c4a_commit, producer, out_dir = sys.argv[3], sys.argv[4], Path(sys.argv[5])
    pr = json.load(open(sys.argv[6])) if len(sys.argv) > 6 else None
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in m["protocols"]:
        links = lab_links(p, pr)
        file_iri = p["links"][0]["detail"].split("/activity-details-v1/")[0] if p["links"] else None
        if not links:
            print(p["protocol_id"], "no links")
            continue
        base = file_iri + "/lab-cdisc-links-v1"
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
        g.add((run, CT.checkModel, Literal(ck["model"])))
        g.add((run, CT.checkPromptSha256, Literal(ck["prompt_sha256"])))
        used = {ck["verdicts"][l["target"]]["request_id"] for l in links if l["target"] in ck["verdicts"]}
        for rid in sorted(used):
            g.add((run, CT.checkRequestId, Literal(rid)))
        if pr:
            g.add((run, CT.proposeRuleVersion, Literal(pr["rule_version"])))
            g.add((run, CT.proposeModel, Literal(pr["model"])))
            g.add((run, CT.proposePromptSha256, Literal(pr["prompt_sha256"])))
            for rid in sorted({l["request_id"] for l in links if l.get("request_id")}):
                g.add((run, CT.proposeRequestId, Literal(rid)))
            u = URIRef(f"{base}/input/proposals")
            g.add((run, PROV.used, u))
            g.add((u, CT.sha256, Literal(hashlib.sha256(Path(sys.argv[6]).read_bytes()).hexdigest())))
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
            if l["specialization"]:
                g.add((a, CT.datasetSpecialization, URIRef(DSS + l["specialization"])))
            for act in l["activities"]:
                g.add((a, CT.forActivity, URIRef(act)))
            g.add((a, CT.matchedText, Literal(l["matched"])))
            g.add((a, CT.matchRule, CT["CdiscMatch-" + RULE[l["tier"]]]))
            for c in l["cols"]:
                g.add((a, CT.matchedColumn, Literal(c)))
            if l["specialization_rule"]:
                g.add((a, CT.specializationRule, Literal(l["specialization_rule"])))
            g.add((a, CT.reviewStatus, CT["ReviewStatus-" + l["status"]]))
            if l.get("confidence"):
                g.add((a, CT.proposalConfidence, Literal(l["confidence"])))
                g.add((a, CT.proposalReason, Literal(l["proposal_reason"])))
            v = ck["verdicts"].get(l["target"])
            if v:
                g.add((a, CT.checkVerdictTest, Literal(v["test_verdict"])))
                g.add((a, CT.checkVerdictSpecialization, Literal(v["specialization_verdict"])))
                g.add((a, CT.checkReason, Literal(v["reason"])))
        out = out_dir / f"{p['protocol_id']}_lab_cdisc_links.trig"
        ds.serialize(destination=str(out), format="trig")
        print(p["protocol_id"], len(links), "links")


if __name__ == "__main__":
    main()
