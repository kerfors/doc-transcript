"""Activity test trees: check again, with the passage of the target, the qualifications the AI check rejected because
their quote is printed in another element than the test or group they qualify.

tree_verify.py (prompt v1) showed the check only the passage the quote came from. For a footnote or note under a
table ("3 Not collected at week 52.") the test it belongs to is printed in another cell ("Amylase3"), so the check could
not tie them and rejected the line (NCT03548935, graph-only agent test 2026-12-16). This step takes a published
activity tests graph, selects the qualification lines with ct:treeCheckVerdict "reject" whose ct:foundIn differs from
the ct:foundIn of the test or group they qualify, and asks the check again with prompt v2: the same line, its passage,
and target_passage, the printed unit of the target. Passages are transcript text (local text graph), with page and
the heading of their section.

Each line checked again gets the new ct:treeCheckVerdict and ct:treeCheckReason (the old ones are replaced) and
ct:treeCheckRun {graph}/tree-recheck-run (model, prompt sha256, request ids, inputs, producer commit). A confirmed line
gets ct:ReviewStatus-aiConfirmed (as tree_write.py gives a line the check confirmed); a rejected line stays toReview.
Nothing else in the graph changes. Earlier triples of this step are replaced, so a run on its own output starts again
from the lines it marked.

Usage: python3 tree_recheck.py ACTIVITY_TESTS_TRIG STRUCTURE_TRIG TEXT_TRIG PRODUCER_COMMIT OUT_DIR [--dry]
With --dry no request is sent; the selected lines are printed.
"""
import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import anthropic
from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

from lab_align import CT, load, sha256_file, transcript_index
from section_link import strict
from tree_verify import EFFORT, MODEL, Answer

HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompts" / "activity_tree_check_v2.md"
REJECT = Literal("reject")


def main():
    dry = "--dry" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--dry"]
    trig_p, struct_p, text_p, producer, out_dir = args[:5]

    text, _, _, _, parent = transcript_index(struct_p, text_p)
    title, sec_of = {}, {}
    for g0 in load(struct_p).graphs():
        for e, v in g0.subject_objects(DCTERMS.title):
            ident = g0.value(e, DCTERMS.identifier)
            title[e] = f"{ident} {v}" if ident else str(v)
        for e, v in g0.subject_objects(CT.withinSection):
            sec_of[e] = v

    def section(e):
        seen = 0
        while e is not None and seen < 20:
            if e in sec_of:
                return title.get(sec_of[e], "")
            e, seen = parent.get(e), seen + 1
        return ""

    def passage(e):
        return {"text": text.get(e, ""), "page": int(m.group(1)) if (m := re.search(r"/el/p(\d+)-", str(e))) else "", "section": section(e)}

    ds = Dataset()
    ds.parse(trig_p, format="trig")
    gs = [c for c in ds.graphs() if str(c.identifier).endswith("/activity-tests-v1")]
    if len(gs) != 1:
        raise SystemExit(f"{trig_p}: expected one activity-tests-v1 graph, found {len(gs)}")
    g = gs[0]
    base = str(g.identifier)
    run = URIRef(base + "/tree-recheck-run")
    marked = set(g.subjects(CT.treeCheckRun, run))
    for t in [t for t in g if t[0] == run or str(t[0]).startswith(str(run) + "/") or t[2] == run]:
        g.remove(t)

    def path(n):
        out = []
        while n is not None and (n, RDF.type, CT.ActivityTestTree) not in g:
            out.insert(0, str(g.value(n, CT.label)))
            n = g.value(n, CT.printedUnder)
        return out, n

    lines, subj = [], {}
    for q in sorted(set(g.subjects(RDF.type, CT.PrintedQualification)), key=str):
        if g.value(q, CT.treeCheckVerdict) != REJECT and q not in marked:
            continue
        target = g.value(q, CT.qualifies)
        if (target, RDF.type, CT.ActivityTestTree) in g:
            continue  # qualifies the Activity itself: no target passage
        qf, tf = g.value(q, CT.foundIn), g.value(target, CT.foundIn)
        if qf is None or tf is None or qf == tf:
            continue
        labels, tree = path(target)
        kind = "test" if (target, RDF.type, CT.PrintedTest) in g else "group"
        key = str(g.value(tree, CT.activityQualifiedKey))
        lid = str(q).rsplit("activity-tests-v1/", 1)[1]
        lines.append({"id": lid, "activity": key.split("::", 1)[1] if "::" in key else key, "claim": "qualification",
                      "kind": str(g.value(q, CT.qualificationKind)).rsplit("-", 1)[1],
                      "quote": str(g.value(q, CT.quote)), "target": f"{kind} \"{' / '.join(labels)}\"",
                      "passage": passage(qf), "target_passage": passage(tf)})
        subj[lid] = q
    print(Path(trig_p).name, "lines", len(lines), flush=True)
    if dry:
        print(json.dumps(lines, indent=1, ensure_ascii=False))
        return

    requests = []
    if lines:
        client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
        user = "LINES\n" + json.dumps(lines, indent=1, ensure_ascii=False)
        with client.messages.stream(model=MODEL, max_tokens=32000, system=PROMPT.read_text(),
                                    output_config={"effort": EFFORT, "format": {
                                        "type": "json_schema", "schema": strict(Answer.model_json_schema())}},
                                    messages=[{"role": "user", "content": user}]) as st:
            resp = st.get_final_message()
        if resp.stop_reason != "end_turn":
            raise SystemExit(f"stop {resp.stop_reason}")
        ans = Answer.model_validate_json("".join(b.text for b in resp.content if b.type == "text"))
        if {v.id for v in ans.lines} != set(subj) or len(ans.lines) != len(lines):
            raise SystemExit("answered ids differ from given ids")
        requests.append(resp.id)
        for v in ans.lines:
            q = subj[v.id]
            g.set((q, CT.treeCheckVerdict, Literal(v.verdict)))
            g.set((q, CT.treeCheckReason, Literal(v.reason)))
            g.set((q, CT.reviewStatus, CT["ReviewStatus-" + ("aiConfirmed" if v.verdict == "confirm" else "toReview")]))
            g.add((q, CT.treeCheckRun, run))
            print(" ", v.id, v.verdict, "|", v.reason, flush=True)

        g.add((URIRef(base), PROV.wasGeneratedBy, run))
        g.add((run, RDF.type, PROV.Activity))
        g.add((run, CT.producerCommit, Literal(producer)))
        g.add((run, PROV.endedAtTime, Literal(datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"), datatype=XSD.dateTime)))
        g.add((run, CT.treeCheckModel, Literal(MODEL)))
        g.add((run, CT.treeCheckPromptSha256, Literal(hashlib.sha256(PROMPT.read_bytes()).hexdigest())))
        for r in requests:
            g.add((run, CT.treeCheckRequestId, Literal(r)))
        for name, p in (("tests", trig_p), ("structure", struct_p), ("text", text_p)):
            u = URIRef(f"{run}/input/{name}")
            g.add((run, PROV.used, u))
            g.add((u, CT.sha256, Literal(sha256_file(p))))

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    one = Dataset()
    for p, ns in ds.namespaces():
        one.bind(p, ns)
    og = one.graph(g.identifier)
    for t in g:
        og.add(t)
    one.serialize(out / Path(trig_p).name, format="trig")


if __name__ == "__main__":
    main()
