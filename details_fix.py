"""Activity details: two one-time fixes found by shacl_check.py (2026-12-11).

    python3 details_fix.py ASPECT_TRIG OUT_DIR [REPOINT_RUNS_JSON]

1. Promise 6. An AI detail reading with no Activity link (ct:forActivityLink) and no review status gets
   ct:ReviewStatus-toReview (activity_write.py now writes the same). The graph gets one more generating activity
   ({graph}/status-fill, ct:ReviewStatusFill) with the input graph (sha256) and this program's commit.
2. Promise 5. With REPOINT_RUNS_JSON: the activity {graph}/crosswalk-repoint that two re-point runs wrote into (two
   ct:producerCommit values, two sha256 values on each input) is split into one activity per run,
   {graph}/crosswalk-repoint/{step} with its inputs under it, as aspects_crosswalk.py now writes. The JSON gives, per
   run, step, producer commit and the sha256 of each input (crosswalk, el_structure_new, el_text_new), with the
   evidence for the pairing. Fails unless the runs give exactly the values in the graph.
Nothing else changes.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import PROV, RDF

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
INPUTS = ('crosswalk', 'el_structure_new', 'el_text_new')


def main():
    aspect, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    runs_p = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    here = Path(__file__).resolve().parent
    if subprocess.check_output(['git', '-C', str(here), 'status', '--porcelain', '--untracked-files=no'],
                               text=True).strip():
        raise SystemExit('doc-transcript has uncommitted changes; commit first so ct:producerCommit names this code')
    code = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()

    ds = Dataset()
    ds.parse(aspect, format='trig')
    graphs = [c for c in ds.graphs() if str(c.identifier).endswith('/activity-details-v1')]
    if len(graphs) != 1:
        raise SystemExit(f'{aspect}: expected one activity-details-v1 graph, found {len(graphs)}')
    g = graphs[0]
    gi = g.identifier
    sha_in = hashlib.sha256(aspect.read_bytes()).hexdigest()

    split = 0
    if runs_p:
        runs = json.loads(runs_p.read_text())['runs']
        old = URIRef(f'{gi}/crosswalk-repoint')
        if {str(o) for o in g.objects(old, CT.producerCommit)} != {r['producer_commit'] for r in runs}:
            raise SystemExit(f'{old}: producer commits differ from the runs given')
        for name in INPUTS:
            inp = URIRef(f'{gi}/input/{name}')
            if {str(o) for o in g.objects(inp, CT.sha256)} != {r['inputs'][name] for r in runs}:
                raise SystemExit(f'{inp}: sha256 values differ from the runs given')
            if set(g.subjects(None, inp)) != {old}:
                raise SystemExit(f'{inp}: used by something other than {old}')
        if set(g.predicate_objects(old)) - {(RDF.type, PROV.Activity), (RDF.type, CT.IriRepointing)} - {
                (PROV.used, URIRef(f'{gi}/input/{n}')) for n in INPUTS} - {
                (CT.producerCommit, Literal(r['producer_commit'])) for r in runs}:
            raise SystemExit(f'{old}: has statements this program does not know')
        g.remove((gi, PROV.wasGeneratedBy, old))
        g.remove((old, None, None))
        for name in INPUTS:
            g.remove((URIRef(f'{gi}/input/{name}'), None, None))
        for r in runs:
            act = URIRef(f"{gi}/crosswalk-repoint/{r['step']}")
            g.add((gi, PROV.wasGeneratedBy, act))
            g.add((act, RDF.type, PROV.Activity))
            g.add((act, RDF.type, CT.IriRepointing))
            g.add((act, CT.producerCommit, Literal(r['producer_commit'])))
            for name in INPUTS:
                inp = URIRef(f'{act}/input/{name}')
                g.add((act, PROV.used, inp))
                g.add((inp, CT.sha256, Literal(r['inputs'][name])))
            split += 1

    filled = [en for en in set(g.subjects(RDF.type, CT.ActivityDetailReading))
              if (en, CT.forActivityLink, None) not in g and (en, CT.reviewStatus, None) not in g]
    for en in filled:
        g.add((en, CT.reviewStatus, CT['ReviewStatus-toReview']))
    if filled or split:
        act = URIRef(f'{gi}/status-fill')
        g.add((gi, PROV.wasGeneratedBy, act))
        g.add((act, RDF.type, PROV.Activity))
        g.add((act, RDF.type, CT.ReviewStatusFill))
        inp = URIRef(f'{gi}/input/activity_details_before_fill')
        g.add((act, PROV.used, inp))
        g.add((inp, CT.sha256, Literal(sha_in)))
        g.add((act, CT.producerCommit, Literal(code)))
    out_dir.mkdir(parents=True, exist_ok=True)
    ds.serialize(destination=out_dir / aspect.name, format='trig')
    print(aspect.name, 'toReview added', len(filled), 'repoint runs split', split)


if __name__ == '__main__':
    main()
