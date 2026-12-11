"""Activity test trees, step 3: write the checked tree reading as an aspect graph, a review sheet and a text view.

Graph {file}/activity-tests-v1 (separate, additive; nothing else changes). Per SoA Activity with a reading:
  {G}/{act} ct:ActivityTestTree  ct:activity <SoA Activity>, ct:activityQualifiedKey, ct:noTestsReason
  {G}/{act}/n{k} ct:PrintedGroup | ct:PrintedTest  ct:label (verbatim), ct:printedUnder (tree or group node),
      ct:foundIn (transcript element) or ct:foundInSoaFootnote (soa-tables annotation), ct:detailItem (published
      Activity detail item), ct:position, ct:reviewStatus, ct:autoAcceptedBy
  {G}/{act}/q{k} ct:PrintedQualification  ct:qualificationKind, ct:quote (verbatim), ct:qualifies (tree or node),
      ct:foundIn / ct:foundInSoaFootnote, ct:reviewStatus, ct:autoAcceptedBy
Nodes and qualifications whose program checks failed are not written (they are listed in the review sheet as findings).
The run (PROV) names the model, prompt, request ids and the sha256 of each input.
With VERIFY_JSON (tree_verify.py): each checked line gets ct:treeCheckVerdict and ct:treeCheckReason; a confirmed line
gets ct:ReviewStatus-aiConfirmed (a second AI reading, not a program rule), a rejected one stays toReview. The run then also names the check
model, prompt and request ids, and the sha256 of the check output.

Usage: python3 tree_write.py INPUTS_JSON READ_JSON CONSOLIDATED_JSON PRODUCER OUT_DIR [VERIFY_JSON]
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
STATUS = {"auto-accepted": "autoAccepted", "ai-confirmed": "aiConfirmed", "toReview": "toReview"}


def main():
    in_p, read_p, cons_p, producer, out_dir = sys.argv[1:6]
    ver_p = sys.argv[6] if len(sys.argv) > 6 else None
    d = json.loads(Path(in_p).read_text())
    rd = json.loads(Path(read_p).read_text())
    vd = json.loads(Path(ver_p).read_text()) if ver_p else None
    if vd:
        if vd["read_sha256"] != hashlib.sha256(Path(read_p).read_bytes()).hexdigest():
            raise SystemExit("VERIFY_JSON was made from another READ_JSON")
        apply_verdicts(rd, vd["verdicts"])
    cons = json.loads(Path(cons_p).read_text())
    qkey = {a["xact_id"]: a["qualified_key"] for a in cons["unified_activities"]}
    pid = d["protocol_id"]
    details = d["graph"]
    file_iri = details.rsplit("/", 1)[0]
    base = file_iri + "/activity-tests-v1"
    G = URIRef(base)
    ds = Dataset()
    ds.bind("ct", CT), ds.bind("prov", PROV), ds.bind("dct", DCTERMS)
    g = ds.graph(G)
    run = URIRef(base + "/run")
    g.add((G, RDF.type, CT.ActivityTests))
    g.add((G, CT.aboutFile, URIRef(file_iri)))
    g.add((G, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, CT.producerCommit, Literal(producer)))
    g.add((run, CT.treeInputsRuleVersion, Literal(d["rule_version"])))
    g.add((run, CT.treeModel, Literal(rd["model"])))
    g.add((run, CT.treePromptSha256, Literal(rd["prompt_sha256"])))
    g.add((run, PROV.startedAtTime, Literal(rd["generated_at"], datatype=XSD.dateTime)))
    for r in rd["requests"]:
        g.add((run, CT.treeRequestId, Literal(r["request_id"])))
    if vd:
        g.add((run, CT.treeCheckModel, Literal(vd["model"])))
        g.add((run, CT.treeCheckPromptSha256, Literal(vd["prompt_sha256"])))
        for r in vd["requests"]:
            g.add((run, CT.treeCheckRequestId, Literal(r["request_id"])))
        u = URIRef(f"{base}/input/check")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(hashlib.sha256(Path(ver_p).read_bytes()).hexdigest())))
    for name, sha in d["inputs"].items():
        u = URIRef(f"{base}/input/{name}")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(sha)))
    g.add((URIRef(f"{base}/input/details"), PROV.wasDerivedFrom, URIRef(details)))

    rows = []
    view = []
    for t in rd["trees"]:
        if "error" in t:
            rows.append({"protocol_id": pid, "xact_id": t["xact_id"], "what": "error", "status": "finding",
                         "label_or_quote": t["error"]})
            continue
        key = t["iri"].rsplit("/", 1)[-1]
        T = URIRef(f"{base}/{key}")
        g.add((T, RDF.type, CT.ActivityTestTree))
        g.add((T, CT.activity, URIRef(t["iri"])))
        g.add((T, CT.activityQualifiedKey, Literal(qkey[t["xact_id"]])))
        if not t["nodes"] and t["no_tests_reason"]:
            g.add((T, CT.noTestsReason, Literal(t["no_tests_reason"])))
        iri_of = {"activity": T}
        written = [n for n in t["nodes"] if n["check"] == "pass"]
        # a node under a group that failed its checks is not written either, nor a qualification of an unwritten
        # node (no dangling ct:printedUnder / ct:qualifies); both become findings in the review sheet
        ok = {"activity"}
        grown = True
        while grown:
            grown = False
            for n in written:
                if n["id"] not in ok and n["parent"] in ok:
                    ok.add(n["id"])
                    grown = True
        for n in written:
            if n["id"] not in ok:
                n["check"], n["status"] = "parent not written", "finding"
        written = [n for n in written if n["id"] in ok]
        for q in t["qualifications"]:
            if q["check"] == "pass" and q["applies_to"] not in ok:
                q["check"], q["status"] = "node not written", "finding"
        for k, n in enumerate(written, start=1):
            iri_of[n["id"]] = URIRef(f"{base}/{key}/n{k}")
        for k, n in enumerate(written, start=1):
            N = iri_of[n["id"]]
            g.add((N, RDF.type, CT.PrintedGroup if n["kind"] == "group" else CT.PrintedTest))
            g.add((N, CT.label, Literal(n["label"])))
            g.add((N, CT.printedUnder, iri_of[n["parent"]]))
            g.add((N, CT.position, Literal(k)))
            if n["element"]:
                g.add((N, CT.foundIn, URIRef(n["element"])))
            if n["footnote"]:
                g.add((N, CT.foundInSoaFootnote, URIRef(n["footnote"])))
            if n["detail_item"]:
                e, i = n["detail_item"].rsplit("/", 1)
                g.add((N, CT.detailItem, URIRef(f"{details}/{e}/item/{i}")))
            g.add((N, CT.reviewStatus, CT["ReviewStatus-" + STATUS[n["status"]]]))
            if n["auto_by"]:
                g.add((N, CT.autoAcceptedBy, Literal(n["auto_by"])))
            if n.get("ai_check"):
                g.add((N, CT.treeCheckVerdict, Literal(n["ai_check"])))
                g.add((N, CT.treeCheckReason, Literal(n["ai_reason"])))
        kq = 0
        for q in t["qualifications"]:
            if q["check"] != "pass":
                continue
            kq += 1
            Q = URIRef(f"{base}/{key}/q{kq}")
            g.add((Q, RDF.type, CT.PrintedQualification))
            g.add((Q, CT.qualificationKind, CT["QualificationKind-" + q["kind"]]))
            g.add((Q, CT.quote, Literal(q["quote"])))
            g.add((Q, CT.qualifies, iri_of[q["applies_to"]]))
            if q["element"]:
                g.add((Q, CT.foundIn, URIRef(q["element"])))
            if q["footnote"]:
                g.add((Q, CT.foundInSoaFootnote, URIRef(q["footnote"])))
            g.add((Q, CT.reviewStatus, CT["ReviewStatus-" + STATUS[q["status"]]]))
            if q["auto_by"]:
                g.add((Q, CT.autoAcceptedBy, Literal(q["auto_by"])))
            if q.get("ai_check"):
                g.add((Q, CT.treeCheckVerdict, Literal(q["ai_check"])))
                g.add((Q, CT.treeCheckReason, Literal(q["ai_reason"])))

        # review sheet and text view
        label = {n["id"]: n["label"] for n in t["nodes"]}
        for n in t["nodes"]:
            rows.append({"protocol_id": pid, "xact_id": t["xact_id"], "activity": t["name"], "what": n["kind"],
                         "node": n["id"], "under": label.get(n["parent"], "(activity)"), "kind": "",
                         "label_or_quote": n["label"], "unit": n["unit"], "detail_item": n["detail_item"],
                         "check": n["check"], "status": n["status"], "auto_by": n["auto_by"],
                         "ai_check": n.get("ai_check", ""), "ai_reason": n.get("ai_reason", ""),
                         "spot_check": spot(pid, t["xact_id"], n["id"]) if n["status"] == "auto-accepted" else ""})
        for q in t["qualifications"]:
            rows.append({"protocol_id": pid, "xact_id": t["xact_id"], "activity": t["name"], "what": "qualification",
                         "node": "", "under": label.get(q["applies_to"], "(activity)"), "kind": q["kind"],
                         "label_or_quote": q["quote"], "unit": q["unit"], "detail_item": "", "check": q["check"],
                         "status": q["status"], "auto_by": q["auto_by"],
                         "ai_check": q.get("ai_check", ""), "ai_reason": q.get("ai_reason", ""),
                         "spot_check": spot(pid, t["xact_id"], q["quote"]) if q["status"] == "auto-accepted" else ""})
        view.append(text_view(t))

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ds.serialize(destination=out / f"{pid}_activity_tests.trig", format="trig")
    cols = ["protocol_id", "xact_id", "activity", "what", "node", "under", "kind", "label_or_quote", "unit",
            "detail_item", "check", "status", "auto_by", "ai_check", "ai_reason", "spot_check"]
    with open(out / f"{pid}_activity_tests_review.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    (out / f"{pid}_activity_tests_view.txt").write_text(f"{pid}\n\n" + "\n".join(view))
    print(pid, "triples", len(g), "rows", len(rows))


def apply_verdicts(rd, verdicts):
    """Verdicts are keyed "{xact_id}|{node id}" and "{xact_id}|q{index}"; every checked line must still be a review
    line marked for the check, and every such line must have a verdict."""
    seen = set()
    for t in rd["trees"]:
        if "error" in t:
            continue
        lines = [(f"{t['xact_id']}|{n['id']}", n) for n in t["nodes"]]
        lines += [(f"{t['xact_id']}|q{k}", q) for k, q in enumerate(t["qualifications"])]
        for key, x in lines:
            marked = x["status"] == "toReview" and bool(x.get("verify"))
            if marked != (key in verdicts):
                raise SystemExit(f"{key}: verdict does not match the lines marked for the check")
            if not marked:
                continue
            seen.add(key)
            x["ai_check"], x["ai_reason"] = verdicts[key]["verdict"], verdicts[key]["reason"]
            if x["ai_check"] == "confirm":
                x["status"] = "ai-confirmed"
    if seen != set(verdicts):
        raise SystemExit(f"verdicts for unknown lines: {sorted(set(verdicts) - seen)[:5]}")


def spot(pid, xact, s):
    """5% spot check of auto-accepted lines, by hash (first byte < 13), as in the Activity details."""
    return "yes" if hashlib.sha256(f"{pid}|{xact}|{s}".encode()).digest()[0] < 13 else ""


def text_view(t):
    lines = [f"## {t['name']} ({t['xact_id']})"]
    if not t["nodes"]:
        lines.append(f"   no tests printed: {t['no_tests_reason']}")
    kids = {}
    for n in t["nodes"]:
        kids.setdefault(n["parent"], []).append(n)

    def mark(x):
        return "" if x["status"] == "auto-accepted" else f"  <{x['status']}>"

    def rec(p, ind):
        for q in t["qualifications"]:
            if q["applies_to"] == p:
                lines.append(" " * ind + f"   [{q['kind']}] \"{q['quote']}\" ({q['unit']}){mark(q)}")
        for n in kids.get(p, []):
            lines.append(" " * ind + ("G " if n["kind"] == "group" else "- ") + f"{n['label']} ({n['unit']}){mark(n)}")
            rec(n["id"], ind + 2)
    rec("activity", 0)
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
