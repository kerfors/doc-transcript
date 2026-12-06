"""Override aligner: binds each target of each proposed override to exactly one transcript element, by page,
element class and a hash of the printed quote (never by element id). Run it at the producer commit the proposal
was made on, and again after every later producer commit (re-resolve). Program only, no model.

    python3 override_align.py PID GRAPH_DIR PROPOSAL_JSON OUT_JSON

GRAPH_DIR holds {pid}_csp_structure.trig and {pid}_csp_text.trig from run.py, at any producer commit.
Matching uses only page + class + SHA-256 and length of the whitespace-collapsed quote, as the public override
graph will hold them. A quote is always the start of the element's text (a cell's text, the text of a row's first
cell with text) or a CellGroup's whole label.

Per target: aligned (one match), gap (0 or 2+ matches). Per override: aligned (every target aligned and the
operation valid on the matched elements), gap, invalid, or superseded (the transcript already has what the
override asks for). OUT_JSON contains protocol text (the quotes): keep it out of public repositories.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import pyoxigraph as ox

CT = 'https://kerfors.github.io/doc-transcript/id/terms/'
P = f'PREFIX ct: <{CT}> PREFIX dct: <http://purl.org/dc/terms/> PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> '

pid, gdir, prop_path, out_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
store = ox.Store()
for name in ('structure', 'text'):
    store.load(path=str(gdir / f'{pid}_csp_{name}.trig'), format=ox.RdfFormat.TRIG)
meta = next(iter(store.query(P + 'SELECT ?tr ?pc WHERE { GRAPH ?g { ?tr a ct:Transcription ; ct:producerCommit ?pc } }')))
T, producer = meta['tr'].value, meta['pc'].value
prop = json.loads(prop_path.read_text())
if prop['pdf_sha256'] not in T:
    raise SystemExit(f'proposal is for file {prop["pdf_sha256"]}, transcript is {T}')


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def h(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def local(iri):
    return iri.rsplit('/csp-text-v1/', 1)[1]


# rows: box, position, page, header, rowgroup type, rowGroup link, first cell text
rows = {}
for r in store.query(P + """SELECT ?row ?box ?pos ?p ?hdr ?rg ?grp WHERE { GRAPH ?g {
        ?row a ct:TableRow ; dct:isPartOf ?box ; ct:position ?pos ; ct:onPage ?p .
        OPTIONAL { ?row ct:isHeader ?hdr } OPTIONAL { ?row a ct:RowGroup . BIND(true AS ?rg) }
        OPTIONAL { ?row ct:rowGroup ?grp } } }"""):
    rows[r['row'].value] = {'box': r['box'].value, 'pos': int(r['pos'].value),
                            'page': int(r['p'].value.rsplit('/page/', 1)[1]),
                            'header': r['hdr'] is not None and r['hdr'].value == 'true',
                            'rowgroup': r['rg'] is not None, 'group': r['grp'].value if r['grp'] else None}
cells = {}
for r in store.query(P + """SELECT ?cell ?row ?col ?txt WHERE { GRAPH ?g { ?cell a ct:TableCell ; dct:isPartOf ?row ;
        ct:inColumn ?c . ?c ct:position ?col } OPTIONAL { GRAPH ?gt { ?cell ct:text ?txt } } }"""):
    cells[r['cell'].value] = {'row': r['row'].value, 'col': int(r['col'].value),
                              'text': norm(r['txt'].value) if r['txt'] else ''}
groups = {}
for r in store.query(P + """SELECT ?gr ?cell ?label WHERE { GRAPH ?g { ?gr a ct:CellGroup ; dct:isPartOf ?cell ;
        ct:label ?label } }"""):
    groups[r['gr'].value] = {'cell': r['cell'].value, 'label': norm(r['label'].value)}
first_text = {}
for c, d in sorted(cells.items(), key=lambda kv: kv[1]['col']):
    if d['text'] and d['row'] not in first_text:
        first_text[d['row']] = d['text']


def page_of(e):
    if e in rows:
        return rows[e]['page']
    if e in cells:
        return rows[cells[e]['row']]['page']
    return rows[cells[groups[e]['cell']]['row']]['page']


def row_of(e):
    if e in rows:
        return e
    if e in cells:
        return cells[e]['row']
    return cells[groups[e]['cell']]['row']


def candidates(cls, page, qhash, qlen):
    if cls == 'TableRow':
        pool = ((e, first_text.get(e, '')) for e, d in rows.items() if d['page'] == page)
        return sorted(e for e, t in pool if len(t) >= qlen and h(t[:qlen]) == qhash)
    if cls == 'TableCell':
        pool = ((e, d['text']) for e, d in cells.items() if rows[d['row']]['page'] == page)
        return sorted(e for e, t in pool if len(t) >= qlen and h(t[:qlen]) == qhash)
    if cls == 'CellGroup':
        return sorted(e for e, d in groups.items() if page_of(e) == page and len(d['label']) == qlen and h(d['label']) == qhash)
    raise ValueError(cls)


def expected_classes(op, role, ai_element):
    if op == 'bandFromCell' and role == 'band':
        return ['CellGroup'] if re.search(r'-g\d+$', ai_element) else ['TableCell']
    return ['TableRow']


def check(op, bound, band_label):
    """Validity and superseded check on the matched elements. Returns (status, note)."""
    by_role = {}
    for t in bound:
        by_role.setdefault(t['role'], []).append(t['bound'])
    members = by_role.get('member', [])
    if op == 'markRowGroup':
        (band,) = by_role['band']
        boxes = {rows[band]['box']} | {rows[m]['box'] for m in members}
        if len(boxes) != 1:
            return 'invalid', 'band and members are in different table boxes'
        if band in members:
            return 'invalid', 'band row is also a member'
        if rows[band]['rowgroup'] and not rows[band]['header'] and all(rows[m]['group'] == band for m in members):
            return 'superseded', 'band row is already a RowGroup heading every member'
        return 'aligned', ''
    if op == 'bandFromCell':
        (band,) = by_role['band']
        boxes = {rows[row_of(band)]['box']} | {rows[m]['box'] for m in members}
        if len(boxes) != 1:
            return 'invalid', 'band cell and members are in different table boxes'
        grp = {rows[m]['group'] for m in members}
        if len(grp) == 1 and None not in grp:
            (g,) = grp
            if rows[g]['rowgroup'] and norm(first_text.get(g, '')) == norm(band_label):
                return 'superseded', 'members already belong to a RowGroup row with this label'
        return 'aligned', ''
    if op == 'joinRows':
        (first,), (nxt,) = by_role['first'], by_role['next']
        if rows[first]['box'] != rows[nxt]['box'] or rows[nxt]['pos'] != rows[first]['pos'] + 1:
            return 'invalid', 'first and next are not consecutive rows of one table box'
        return 'aligned', ''
    raise ValueError(op)


overrides = []
for sec in prop['sections']:
    for p in sec.get('proposals', []):
        op = p['operation']
        targets = []
        for t in p['targets']:
            q = norm(t['quote'])
            tgt = {'role': t['role'], 'page': t['page'], 'quote': q, 'quote_sha256': h(q), 'quote_length': len(q),
                   'ai_element': t['element']}
            tgt['expected_class'] = expected_classes(op, t['role'], t['element'])[0]
            m = candidates(tgt['expected_class'], t['page'], tgt['quote_sha256'], tgt['quote_length'])
            tgt['matches'] = [local(e) for e in m]
            if len(m) == 1:
                tgt['alignment'], tgt['bound'] = 'aligned', m[0]
            else:
                tgt['alignment'] = 'gap'
                tgt['gap_reason'] = 'no element on that page starts with the quote' if not m else f'{len(m)} elements match'
            targets.append(tgt)
        key_src = op + '|' + '|'.join(sorted(f"{t['role']}:{t['page']}:{t['quote_sha256']}" for t in targets))
        ov = {'section_id': sec['section_id'], 'override': hashlib.sha256(key_src.encode()).hexdigest()[:12],
              'operation': op, 'band_label': p['band_label'], 'reason': p['reason'], 'targets': targets}
        roles = [t['role'] for t in targets]
        need = {'markRowGroup': {'band': 1}, 'bandFromCell': {'band': 1}, 'joinRows': {'first': 1, 'next': 1}}[op]
        if any(roles.count(r) != n for r, n in need.items()) or (op != 'joinRows' and roles.count('member') == 0):
            ov['status'], ov['note'] = 'invalid', f'targets {roles} do not fit {op}'
        elif any(t['alignment'] == 'gap' for t in targets):
            ov['status'], ov['note'] = 'gap', 'one or more targets not aligned'
        else:
            ov['status'], ov['note'] = check(op, targets, p['band_label'])
        for t in targets:
            if 'bound' in t:
                t['bound'] = local(t['bound'])
                t['same_id_as_ai'] = t['bound'] == t['ai_element']
        overrides.append(ov)

result = {'pid': pid, 'transcription': T, 'producer_commit': producer, 'proposal_producer_commit': prop['producer_commit'],
          'proposal_file': str(prop_path), 'overrides': overrides,
          'not_handled': [dict(n, section_id=s['section_id']) for s in prop['sections'] for n in s.get('not_handled', [])],
          'errors': [s['section_id'] for s in prop['sections'] if 'error' in s]}
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False))
counts = {}
for o in overrides:
    counts[o['status']] = counts.get(o['status'], 0) + 1
print(pid, producer[:7], counts, 'not_handled', len(result['not_handled']))
