"""Whole printed text of each eligibility criterion entry, added by program to a published Activity details graph.

A section link quote holds only the words that carry the link (prompts/section_link_v1.md), and a criterion's sub-items
printed as elements of their own (a list under "Have a calcitonin level of:") are not in it. So a printed threshold
can be missing from every quote of the criterion. This step adds, to every entry of kind eligibility_criterion, the
printed text of the element its quotes were found in, followed by the text of the elements printed inside it (its
sub-items), in printed order. Nothing is read by AI and nothing is interpreted: it is the transcript text of those
elements, as printed (list markers kept, table cells joined with " | ").

    {entry} ct:printedCriterion {entry}/criterion .
    {entry}/criterion a ct:PrintedCriterionText ; ct:text "..." ; ct:quoteSha256 "..." ;
        ct:foundIn <element> ; ct:includesElement <element>, <sub-element> ... ;
        prov:wasGeneratedBy {graph}/criterion-text-run .

Additive: earlier triples of this step in the graph are replaced; every other triple stays as it is. An entry whose
quotes were found in no element (or in more than one) gets no criterion text and is listed on stdout. The view JSON
entry gets "criterion_text".

Usage: python3 criterion_text.py ACTIVITY_DETAILS_TRIG VIEW_JSON STRUCTURE_TRIG TEXT_TRIG PRODUCER_COMMIT OUT_DIR
"""
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, URIRef
from rdflib.namespace import PROV, RDF

from activity_write import CT, OA
from lab_align import load, quote_hash, sha256_file, transcript_index

KIND = CT["DetailKind-eligibility_criterion"]


def main():
    trig_p, view_p, struct_p, text_p, producer, out_dir = sys.argv[1:7]
    view = json.loads(Path(view_p).read_text())
    pid, base = view["protocol_id"], view["graph"]
    G = URIRef(base)
    run = URIRef(base + "/criterion-text-run")

    text, _, _, _, parent = transcript_index(struct_p, text_p)
    pos, types = {}, {}
    for g in load(struct_p).graphs():
        for e, v in g.subject_objects(CT.position):
            pos[e] = int(v)
        for e, c in g.subject_objects(RDF.type):
            types.setdefault(e, set()).add(c)
    kids = {}
    for c, p in parent.items():
        kids.setdefault(p, []).append(c)

    def parts(e):
        out = [e]
        for c in sorted(kids.get(e, []), key=lambda x: (pos.get(x, 0), str(x))):
            out += parts(c)
        return out

    ds = Dataset()
    ds.parse(trig_p, format="trig")
    g = ds.graph(G)
    old = [t for t in g if t[0] == run or t[2] == run or t[1] == CT.printedCriterion
           or str(t[0]).endswith("/criterion") and str(t[0]).startswith(base + "/eligibility_criterion-")]
    for t in old:
        g.remove(t)

    g.add((G, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, CT.producerCommit, Literal(producer)))
    for name, p in (("structure", struct_p), ("text", text_p)):
        u = URIRef(f"{base}/criterion-text-run/input/{name}")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(sha256_file(p))))

    done, skipped = 0, []
    for en in sorted(set(g.subjects(CT.detailKind, KIND)), key=str):
        els = {g.value(q, CT.foundIn) for q in g.objects(en, OA.hasTarget)} - {None}
        if len(els) != 1:
            skipped.append((str(en).rsplit("/", 1)[1], len(els)))
            continue
        el = els.pop()
        if el not in text and el not in kids:
            skipped.append((str(en).rsplit("/", 1)[1], "element not in transcript"))
            continue
        chunks = []
        for x in parts(el):
            t = text.get(x)
            if not t:
                continue
            sep = " | " if CT.TableCell in types.get(x, ()) and chunks else " "
            chunks.append((sep, t))
        full = "".join((s if i else "") + t for i, (s, t) in enumerate(chunks))
        node = URIRef(f"{en}/criterion")
        g.add((en, CT.printedCriterion, node))
        g.add((node, RDF.type, CT.PrintedCriterionText))
        g.add((node, CT.text, Literal(full)))
        g.add((node, CT.quoteSha256, Literal(quote_hash(full))))
        g.add((node, CT.foundIn, el))
        for x in parts(el):
            if text.get(x):
                g.add((node, CT.includesElement, x))
        g.add((node, PROV.wasGeneratedBy, run))
        view["entries"][str(en).rsplit("/", 1)[1]]["criterion_text"] = full
        done += 1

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
    print(pid, "criterion texts", done, "skipped", skipped)


if __name__ == "__main__":
    main()
