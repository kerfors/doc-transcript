"""Activity test trees: give the lines that only the AI check accepted their own review status (one-time, 2026-12-11).

    python3 tree_status.py ASPECT_TRIG OUT_DIR

Until 2026-12-11 tree_write.py marked a line confirmed by the independent AI check (tree_verify.py) as
ct:ReviewStatus-autoAccepted with ct:autoAcceptedBy "AI check". That is a second AI reading, not a program rule. This
program rewrites a published activity tests graph so that each such line has ct:ReviewStatus-aiConfirmed and no
ct:autoAcceptedBy; ct:treeCheckVerdict and ct:treeCheckReason stay. tree_write.py now writes the same directly.
Fails if a line with verdict "confirm" is not autoAccepted by "AI check", if a line autoAccepted by "AI check" has no
verdict "confirm", or if a line with verdict "reject" is not toReview. Nothing else in the graph changes.
The graph gets one more generating activity ({graph}/status-split, ct:ReviewStatusSplit) with the input graph
(sha256) and this program's commit.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import PROV, RDF

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
AI = Literal('AI check')


def main():
    aspect, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    here = Path(__file__).resolve().parent
    if subprocess.check_output(['git', '-C', str(here), 'status', '--porcelain', '--untracked-files=no'],
                               text=True).strip():
        raise SystemExit('doc-transcript has uncommitted changes; commit first so ct:producerCommit names this code')
    code = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()

    ds = Dataset()
    ds.parse(aspect, format='trig')
    graphs = [c for c in ds.graphs() if str(c.identifier).endswith('/activity-tests-v1')]
    if len(graphs) != 1:
        raise SystemExit(f'{aspect}: expected one activity-tests-v1 graph, found {len(graphs)}')
    g = graphs[0]
    gi = g.identifier

    confirmed = set(g.subjects(CT.treeCheckVerdict, Literal('confirm')))
    rejected = set(g.subjects(CT.treeCheckVerdict, Literal('reject')))
    by_ai = set(g.subjects(CT.autoAcceptedBy, AI))
    if confirmed != by_ai:
        raise SystemExit(f'{aspect}: confirmed lines {len(confirmed)} differ from lines autoAccepted by "AI check" '
                         f'{len(by_ai)}')
    for x in confirmed:
        if set(g.objects(x, CT.reviewStatus)) != {CT['ReviewStatus-autoAccepted']}:
            raise SystemExit(f'{x}: verdict confirm but status is not autoAccepted')
        if set(g.objects(x, CT.autoAcceptedBy)) != {AI}:
            raise SystemExit(f'{x}: verdict confirm with another ct:autoAcceptedBy')
    for x in rejected:
        if set(g.objects(x, CT.reviewStatus)) != {CT['ReviewStatus-toReview']}:
            raise SystemExit(f'{x}: verdict reject but status is not toReview')

    for x in confirmed:
        g.remove((x, CT.reviewStatus, CT['ReviewStatus-autoAccepted']))
        g.remove((x, CT.autoAcceptedBy, AI))
        g.add((x, CT.reviewStatus, CT['ReviewStatus-aiConfirmed']))
    act = URIRef(f'{gi}/status-split')
    g.add((gi, PROV.wasGeneratedBy, act))
    g.add((act, RDF.type, PROV.Activity))
    g.add((act, RDF.type, CT.ReviewStatusSplit))
    inp = URIRef(f'{gi}/input/activity_tests_before_split')
    g.add((act, PROV.used, inp))
    g.add((inp, CT.sha256, Literal(hashlib.sha256(aspect.read_bytes()).hexdigest())))
    g.add((act, CT.producerCommit, Literal(code)))
    out_dir.mkdir(parents=True, exist_ok=True)
    ds.serialize(destination=out_dir / aspect.name, format='trig')
    print(aspect.name, 'aiConfirmed', len(confirmed), 'rejected (toReview)', len(rejected))


if __name__ == '__main__':
    main()
