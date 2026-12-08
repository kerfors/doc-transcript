"""Re-point an aspect graph from csp-text-v1 element IRIs to /el/ element IRIs (one-time, D1-D7 2026-12-08).

    python3 aspects_reiri.py OLD_BUILD_DIR NEW_BUILD_DIR PID ASPECT_TRIG OUT_DIR

OLD_BUILD_DIR is the transcript build the aspect graph was aligned with: its {pid}_csp_text.trig must have the sha256
the graph records for its input 'text' (fail otherwise). NEW_BUILD_DIR is the build of the same file with the
printed-start minter, from the same transcript code, so both records have the same tree. The map old id -> new id
comes from walking both records in parallel (sections, blocks, items, notes, captions, boxes) and, for table rows,
from the box and the row position; cells, cell groups and cell items keep their suffix under the mapped row. Ids
that both builds mint alike (image-page boxes 'img{page}-{table}') map to themselves.
Only element IRIs change: every {file}/csp-text-v1/{id} in the graph becomes {file}/el/{new id}. The graph gets a
second generating activity ({graph}/reiri, ct:IriRepointing) with the old and new transcript inputs (sha256) and
this program's commit. Fails on any element IRI it cannot map.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import PROV, RDF

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
OLD_EL = re.compile(r'^(https://kerfors\.github\.io/soa-tables/id/sha256/[0-9a-f]{64})/csp-text-v1/(.+)$')


def id_map(old_dir: Path, new_dir: Path, pid: str) -> dict:
    O = json.loads((old_dir / f'{pid}_csp.json').read_text())
    N = json.loads((new_dir / f'{pid}_csp.json').read_text())
    m = {}

    def walk(a, b):
        if isinstance(a, dict):
            if set(a) != set(b):
                raise ValueError(f'records differ: {sorted(set(a) ^ set(b))}')
            for k in a:
                if k in ('id', 'parent_id', 'caption_id', 'front_id', 'body_id') and isinstance(a[k], str):
                    m[a[k]] = b[k]
                elif k == 'note_ids':
                    m.update(zip(a[k], b[k]))
                else:
                    walk(a[k], b[k])
        elif isinstance(a, list):
            if len(a) != len(b):
                raise ValueError('records differ in length')
            for x, y in zip(a, b):
                walk(x, y)
        elif a != b:
            raise ValueError(f'records differ: {a!r} vs {b!r}')
    keys = ('cover', 'front', 'body', 'appended', 'front_id', 'body_id')
    walk({k: O[k] for k in keys}, {k: N[k] for k in keys})
    TO = json.loads((old_dir / f'{pid}_tables.json').read_text())
    TN = json.loads((new_dir / f'{pid}_tables.json').read_text())
    if len(TO) != len(TN):
        raise ValueError('table records differ in length')
    ds = Dataset(default_union=True)
    ds.parse(new_dir / f'{pid}_csp_structure.trig', format='trig')
    rows = {}
    for r in ds.subjects(RDF.type, CT.TableRow):
        box = str(ds.value(r, URIRef('http://purl.org/dc/terms/isPartOf'))).split('/el/', 1)[1]
        rows[(box, int(ds.value(r, CT.position)))] = str(r).split('/el/', 1)[1]
    for a, b in zip(TO, TN):
        if m.get(a['box'], a['box']) != b['box']:
            raise ValueError(f"box {a['box']} maps to {m.get(a['box'])}, table record has {b['box']}")
        m[a['box']] = b['box']
        if a['kind'] != 'table':
            continue
        for k in range(1, len(a['rows']) + 1):
            m[f"{a['box']}-r{k:03d}"] = rows[(b['box'], k)]
            for j in range(max(a['ncols']) if a['ncols'] else 0):
                m[f"{a['box']}-c{j + 1:02d}"] = f"{b['box']}-c{j + 1:02d}"
    return m


def new_local(old_local: str, m: dict) -> str:
    if old_local in m:
        return m[old_local]
    mt = re.match(r'^(.*-r\d{3})(-c\d{2}(?:-[gi]\d{2})?)$', old_local)
    if mt and mt.group(1) in m:
        return m[mt.group(1)] + mt.group(2)
    if re.fullmatch(r'img\d+-t\d+', old_local):
        return old_local
    raise ValueError(f'cannot map element id {old_local!r}')


def main():
    old_dir, new_dir, pid, aspect, out_dir = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5])
    ds = Dataset()
    ds.parse(aspect, format='trig')
    graphs = [g for g in ds.graphs() if len(g)]
    if len(graphs) != 1:
        raise ValueError(f'expected one graph in {aspect}')
    g = graphs[0]
    gi = g.identifier
    text_in = URIRef(f'{gi}/input/text')
    recorded = str(g.value(text_in, CT.sha256))
    old_sha = hashlib.sha256((old_dir / f'{pid}_csp_text.trig').read_bytes()).hexdigest()
    if recorded != old_sha:
        raise ValueError(f'{pid}: aspect graph was aligned with text {recorded}, old build has {old_sha}')
    m = id_map(old_dir, new_dir, pid)

    def conv(t):
        if isinstance(t, URIRef):
            mt = OLD_EL.match(str(t))
            if mt:
                return URIRef(f'{mt.group(1)}/el/{new_local(mt.group(2), m)}'), 1
        return t, 0
    out = Dataset()
    for p, ns in ds.namespaces():
        out.bind(p, ns)
    og = out.graph(gi)
    n = 0
    for s, p, o in g:
        s2, a = conv(s)
        o2, b = conv(o)
        n += a + b
        og.add((s2, p, o2))
    here = Path(__file__).resolve().parent
    code = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()
    act = URIRef(f'{gi}/reiri')
    og.add((gi, PROV.wasGeneratedBy, act))
    og.add((act, RDF.type, PROV.Activity))
    og.add((act, RDF.type, CT.IriRepointing))
    og.add((act, PROV.used, text_in))
    for name in ('structure', 'text'):
        inp = URIRef(f'{gi}/input/el_{name}')
        og.add((act, PROV.used, inp))
        og.add((inp, CT.sha256, Literal(hashlib.sha256((new_dir / f'{pid}_csp_{name}.trig').read_bytes()).hexdigest())))
    og.add((act, CT.producerCommit, Literal(code)))
    out_dir.mkdir(parents=True, exist_ok=True)
    out.serialize(destination=out_dir / aspect.name, format='trig')
    left = [str(t) for t in og.all_nodes() if isinstance(t, URIRef) and '/csp-text-v1/' in str(t)]
    if left:
        raise ValueError(f'old element IRIs left: {left[:3]}')
    print(pid, 'element IRIs re-pointed', n)


if __name__ == '__main__':
    main()
