"""Override applier: builds the reviewed view of one transcription from the transcript graphs and the accepted
overrides bound at the transcript's producer commit. The transcript graphs are read, never changed.

    python3 override_apply.py PID GRAPH_DIR OVERRIDE_DIR OUT_DIR

GRAPH_DIR holds {pid}_csp_structure.trig, {pid}_csp_text.trig and {pid}_csp.json from run.py. OVERRIDE_DIR holds
{pid}_overrides.trig and {pid}_overrides_text.trig from override_write.py. An override is applied only when its
review status is accepted and its alignment at this producer commit is aligned, with every target bound.

Writes OUT_DIR/{pid}_csp_structure.trig (graph {T}/reviewed) and OUT_DIR/{pid}_csp_text.trig (graph
{T}/reviewed/text), plus a copy of {pid}_csp.json, so ai_check.py can read OUT_DIR as a GRAPH_DIR. View-only
choices: a band node made by bandFromCell is placed right before its first member row, and the rows of that table
box are renumbered (ct:position only; IRIs unchanged); it gets ct:text = the band label in the view text graph. Output contains protocol text.
"""
import shutil
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
OA = Namespace('http://www.w3.org/ns/oa#')

pid, gdir, odir, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
src = Dataset()
for f in (gdir / f'{pid}_csp_structure.trig', gdir / f'{pid}_csp_text.trig',
          odir / f'{pid}_overrides.trig', odir / f'{pid}_overrides_text.trig'):
    src.parse(f, format='trig')
tr = next(s for s, _, _, _ in src.quads((None, RDF.type, CT.Transcription, None)))
T = str(tr)
M = T.rsplit('/csp-text-v1', 1)[0]
S = src.graph(URIRef(T))
producer = str(S.value(tr, CT.producerCommit))
X = src.graph(URIRef(f'{T}/text'))
O = src.graph(URIRef(f'{M}/overrides'))
OT = src.graph(URIRef(f'{M}/overrides/text'))

view = Dataset()
for p, ns in src.namespaces():
    view.bind(p, ns)
V = view.graph(URIRef(f'{T}/reviewed'))
VT = view.graph(URIRef(f'{T}/reviewed/text'))
for t in S:
    V.add(t)
for t in X:
    VT.add(t)
V.add((URIRef(f'{T}/reviewed'), PROV.wasDerivedFrom, tr))
V.add((URIRef(f'{T}/reviewed'), PROV.wasDerivedFrom, URIRef(f'{M}/overrides')))


def bound(target):
    b = URIRef(f'{target}/binding/{producer}')
    if (target, CT.binding, b) not in O:
        return None
    if O.value(b, CT.alignment) != CT['AlignmentOutcome-aligned']:
        return None
    return O.value(b, CT.element)


applied, skipped, inserts = [], [], []
for ov in sorted(O.subjects(RDF.type, CT.Override)):
    if O.value(ov, CT.reviewStatus) != CT['ReviewStatus-accepted']:
        skipped.append((ov, 'not accepted'))
        continue
    st = O.value(URIRef(f'{M}/overrides/alignment/{producer}/{str(ov).rsplit("/", 1)[1]}'), CT.overrideStatus)
    if st != CT['AlignmentOutcome-aligned']:
        skipped.append((ov, f'alignment at {producer[:7]}: {st}'))
        continue
    roles = {}
    for ti in O.objects(ov, OA.hasTarget):
        roles.setdefault(str(O.value(ti, CT.role)).rsplit('Role-', 1)[1], []).append(bound(ti))
    if any(e is None for es in roles.values() for e in es):
        skipped.append((ov, 'a target is not bound at this commit'))
        continue
    op = str(O.value(ov, CT.operation)).rsplit('Op-', 1)[1]
    members = roles.get('member', [])
    if op == 'markRowGroup':
        (band,) = roles['band']
        V.add((band, RDF.type, CT.RowGroup))
        V.remove((band, CT.isHeader, None))
        for m in members:
            V.remove((m, CT.rowGroup, None))
            V.add((m, CT.rowGroup, band))
    elif op == 'bandFromCell':
        (cell,) = roles['band']
        row = V.value(cell, DCTERMS.isPartOf)
        while (row, RDF.type, CT.TableRow) not in V:
            row = V.value(row, DCTERMS.isPartOf)
        band = URIRef(f"{T}/overrides/{str(ov).rsplit('/', 1)[1]}/band")
        first = min(members, key=lambda m: int(V.value(m, CT.position)))
        V.add((band, RDF.type, CT.TableRow))
        V.add((band, RDF.type, CT.RowGroup))
        V.add((band, DCTERMS.isPartOf, V.value(row, DCTERMS.isPartOf)))
        V.add((band, CT.onPage, V.value(first, CT.onPage)))
        inserts.append((band, first))
        V.add((band, CT.labelPrintedInCell, cell))
        V.add((band, PROV.wasDerivedFrom, ov))
        VT.add((band, CT.text, OT.value(ov, CT.bandLabel)))
        for m in members:
            V.remove((m, CT.rowGroup, None))
            V.add((m, CT.rowGroup, band))
    elif op == 'joinRows':
        (first,), (nxt,) = roles['first'], roles['next']
        V.add((nxt, CT.joinsRow, first))
        if (first, RDF.type, CT.RowGroup) in V:
            V.remove((nxt, CT.isHeader, None))
    elif op == 'markHeaderRow':
        (hdr,) = roles['header']
        V.add((hdr, CT.isHeader, Literal(True)))
    else:
        raise SystemExit(f'unknown operation {op}')
    applied.append(ov)

# place new band rows before their first member and renumber the rows of each box touched
for box in {V.value(b, DCTERMS.isPartOf) for b, _ in inserts}:
    rows = sorted((r for r in V.subjects(DCTERMS.isPartOf, box) if (r, RDF.type, CT.TableRow) in V
                   and V.value(r, CT.position) is not None), key=lambda r: int(V.value(r, CT.position)))
    before = {f: b for b, f in inserts if V.value(b, DCTERMS.isPartOf) == box}
    order = []
    for r in rows:
        if r in before:
            order.append(before[r])
        order.append(r)
    for k, r in enumerate(order, start=1):
        V.set((r, CT.position, Literal(k, datatype=XSD.integer)))

out.mkdir(parents=True, exist_ok=True)
for graph, name in ((V, 'structure'), (VT, 'text')):
    one = Dataset()
    for p, ns in view.namespaces():
        one.bind(p, ns)
    og = one.graph(graph.identifier)
    for t in graph:
        og.add(t)
    one.serialize(destination=out / f'{pid}_csp_{name}.trig', format='trig')
shutil.copy(gdir / f'{pid}_csp.json', out / f'{pid}_csp.json')
print(pid, producer[:7], 'applied', len(applied), 'skipped', len(skipped), *[f'{str(o).rsplit("/", 1)[1]}: {w}' for o, w in skipped])
