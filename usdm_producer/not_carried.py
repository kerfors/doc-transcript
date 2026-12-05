"""Not-carried report: transcript content nodes that no USDM instance derives from (TEST).

Content nodes: csp-text Paragraph, ListItem, TableBox, FigureBox, BoxNote, CoverPage; soa-tables UnifiedActivity,
UnifiedColumn, ColumnPropertyValue, ConsolidatedCell, UnifiedAnnotation. Redactions are listed apart: content
the document does not give. Headings, TOC entries, containers and pages are structure, not content.
Carried = object of prov:wasDerivedFrom in the USDM provenance graph, or (for a TableBox) its soa-tables table is.
Output: {pid}_not_carried.csv (one row per content node) and a summary on stdout.
"""
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

from rdflib import Dataset

csp_structure, soa_trig, prov_trig, out_csv = (Path(a) for a in sys.argv[1:5])
extra = [Path(a) for a in sys.argv[5:]]  # optional: the tables structure graph
ds = Dataset()
for f in (csp_structure, soa_trig, prov_trig, *extra):
    ds.parse(f, format='trig')
P = """PREFIX ct: <https://kerfors.github.io/csp-transcribe/id/terms/> PREFIX st: <https://kerfors.github.io/soa-tables/id/terms/>
PREFIX dct: <http://purl.org/dc/terms/> PREFIX prov: <http://www.w3.org/ns/prov#>\n"""
carried = {str(r.s) for r in ds.query(P + "SELECT DISTINCT ?s WHERE { GRAPH ?g { ?u prov:wasDerivedFrom ?s } }")}
for r in ds.query(P + "SELECT ?b ?t WHERE { GRAPH ?g { ?b a ct:TableBox ; dct:hasPart ?t } }"):
    if str(r.t) in carried:
        carried.add(str(r.b))
# a table cell is carried when it or an item or group inside it is; a table box when any of its cells is
for r in ds.query(P + """SELECT ?c ?x WHERE { GRAPH ?g { ?c a ct:TableCell . ?x dct:isPartOf+ ?c } }"""):
    if str(r.x) in carried:
        carried.add(str(r.c))
for r in ds.query(P + """SELECT ?b ?c WHERE { GRAPH ?g { ?c a ct:TableCell ; dct:isPartOf ?row . ?row dct:isPartOf ?b } }"""):
    if str(r.c) in carried:
        carried.add(str(r.b))

# lowest numbered section (or front-matter section / appended page) for each csp node
where = {}
for r in ds.query(P + """SELECT ?n ?id ?title ?depth WHERE { GRAPH ?g {
    ?n dct:isPartOf+ ?s . ?s a ct:Section ; dct:title ?title . OPTIONAL { ?s dct:identifier ?id }
    { SELECT ?s (COUNT(?anc) AS ?depth) WHERE { ?s dct:isPartOf+ ?anc } GROUP BY ?s } } }"""):
    n = str(r.n)
    if n not in where or int(r.depth) > where[n][2]:
        label = str(r.id) if r.id else f'(front) {r.title}'
        if r.id is None and n in where and where[n][0][0].isdigit():
            continue
        where[n] = (label, str(r.title), int(r.depth))
# prefer the numbered section over an unnumbered sub-heading
for r in ds.query(P + """SELECT ?n ?id ?title WHERE { GRAPH ?g { ?n dct:isPartOf+ ?s . ?s dct:identifier ?id ; dct:title ?title .
    FILTER NOT EXISTS { ?n dct:isPartOf+ ?s2 . ?s2 dct:identifier ?id2 ; dct:isPartOf+ ?s } } }"""):
    where[str(r.n)] = (str(r.id), str(r.title), 0)

rows = []
csp_classes = ['Paragraph', 'LabelledItem', 'ListItem', 'TableBox', 'TableCell', 'FigureBox', 'BoxNote', 'CoverPage',
               'Redaction']
for cls in csp_classes:
    for r in ds.query(P + f"SELECT ?n WHERE {{ GRAPH ?g {{ ?n a ct:{cls} }} }}"):
        n = str(r.n)
        if '/appended-p' in n:
            sec = ('(appended page)', '', 0)
        else:
            sec = where.get(n, ('(none)', '', 0))
        status = 'redacted' if cls == 'Redaction' else ('carried' if n in carried else 'not_carried')
        rows.append({'producer': 'csp-text', 'class': cls, 'section': sec[0], 'section_title': sec[1],
                     'status': status, 'node': n})
for cls in ['UnifiedActivity', 'UnifiedColumn', 'ColumnPropertyValue', 'ConsolidatedCell', 'UnifiedAnnotation']:
    for r in ds.query(P + f"SELECT ?n WHERE {{ GRAPH ?g {{ ?n a st:{cls} }} }}"):
        n = str(r.n)
        rows.append({'producer': 'soa-tables', 'class': cls, 'section': '1.3', 'section_title': 'Schedule of Activities (SoA)',
                     'status': 'carried' if n in carried else 'not_carried', 'node': n})

with open(out_csv, 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: (r['producer'], r['section'], r['class'], r['node'])))

print('by producer and class (carried / not carried / redacted):')
c = defaultdict(Counter)
for r in rows:
    c[(r['producer'], r['class'])][r['status']] += 1
for k in sorted(c):
    print(f'  {k[0]:10} {k[1]:20} {dict(c[k])}')


def top(s):
    return s.split('.')[0] if s[:1].isdigit() else s


print('\ncsp-text content by top-level section (carried / not carried):')
s = defaultdict(Counter)
titles = {}
for r in rows:
    if r['producer'] == 'csp-text' and r['status'] != 'redacted':
        s[top(r['section'])][r['status']] += 1
for k in sorted(s, key=lambda x: (not x[:1].isdigit(), int(x) if x.isdigit() else 0, x)):
    print(f'  {k:45} {dict(s[k])}')
