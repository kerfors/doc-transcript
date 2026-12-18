"""Override aligner: binds each target of each proposed override to exactly one transcript element, by page,
element class and a hash of the printed quote (never by element id). Run it at the producer commit the proposal
was made on, and again after every later producer commit (re-resolve). Program only, no model.

    python3 override_align.py PID GRAPH_DIR PROPOSAL_JSON OUT_JSON     first alignment, at the proposal's commit
    python3 override_align.py PID GRAPH_DIR ALIGNED_JSON OUT_JSON      re-resolve, at any later commit

GRAPH_DIR holds {pid}_csp_structure.trig and {pid}_csp_text.trig from run.py, at any producer commit.
Matching uses only page + class + SHA-256 and length of the whitespace-collapsed quote, as the public override
graph will hold them, plus the occurrence number when several elements on the page match. At the first alignment
(same producer commit as the proposal) the occurrence is taken from the element id the model named; on re-resolve
only page, class, hash, length and occurrence are used. A target with an empty quote (a row with no text) matches
only rows with no text on that page, by occurrence. A quote is always the start of the element's text (a cell's text, the text of a row's first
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
reresolve = 'overrides' in prop
if prop['transcription'] != T:
    raise SystemExit(f'input is for {prop["transcription"]}, transcript is {T}')
if not reresolve and prop['producer_commit'] != producer:
    raise SystemExit(f'first alignment must run at the proposal commit {prop["producer_commit"]}, graphs are {producer}')


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def key(s):
    return re.sub(r'[^0-9a-z]', '', s.lower())


def h(s):
    return hashlib.sha256(key(s).encode('utf-8')).hexdigest()


def local(iri):
    return iri.rsplit('/el/', 1)[1]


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
# other text elements (splitColumns targets): class, page, text (a heading: number and title)
TEXT_CLASSES = ('ListItem', 'Paragraph', 'BoxNote', 'Note', 'ListLead', 'LabelledItem', 'Section')
texts = {}
for r in store.query(P + """SELECT ?e ?cls ?p ?txt ?num ?title WHERE { GRAPH ?g { ?e a ?cls ; ct:onPage ?p .
        OPTIONAL { ?e dct:identifier ?num } OPTIONAL { ?e dct:title ?title } }
        OPTIONAL { GRAPH ?gt { ?e ct:text ?txt } } }"""):
    cls = r['cls'].value.rsplit('/', 1)[-1]
    if cls in TEXT_CLASSES:
        t = r['txt'].value if r['txt'] else f"{r['num'].value if r['num'] else ''} {r['title'].value if r['title'] else ''}"
        texts[(cls, r['e'].value)] = (int(r['p'].value.rsplit('/page/', 1)[1]), norm(t))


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


def order(e):
    """Document order on a page: box, row position, column, group."""
    r = rows[row_of(e)]
    col = cells[e]['col'] if e in cells else cells[groups[e]['cell']]['col'] if e in groups else 0
    return (r['box'], r['pos'], col, e)


def candidates(cls, page, qhash, qlen):
    if cls == 'TableRow':
        pool = [(e, first_text.get(e, '')) for e, d in rows.items() if d['page'] == page]
        if qlen == 0:  # empty key
            return sorted((e for e, t in pool if t == ''), key=order)
        return sorted((e for e, t in pool if len(key(t)) >= qlen and h(key(t)[:qlen]) == qhash), key=order)
    if cls == 'TableCell':
        pool = ((e, d['text']) for e, d in cells.items() if rows[d['row']]['page'] == page)
        return sorted((e for e, t in pool if len(key(t)) >= qlen and h(key(t)[:qlen]) == qhash), key=order)
    if cls == 'CellGroup':
        return sorted((e for e, d in groups.items() if page_of(e) == page and len(key(d['label'])) == qlen
                       and h(d['label']) == qhash), key=order)
    if cls in TEXT_CLASSES:
        return sorted(e for (c, e), (p, t) in texts.items() if c == cls and p == page and len(key(t)) >= qlen
                      and h(key(t)[:qlen]) == qhash)
    raise ValueError(cls)


def bind(tgt):
    m = candidates(tgt['expected_class'], tgt['page'], tgt['quote_sha256'], tgt['quote_length'])
    tgt['matches'] = [local(e) for e in m]
    if tgt.get('occurrence') is None and len(m) > 1 and not reresolve and f"{T.rsplit('/csp-text-v1', 1)[0]}/el/{tgt['ai_element']}" in m:
        tgt['occurrence'] = m.index(f"{T.rsplit('/csp-text-v1', 1)[0]}/el/{tgt['ai_element']}") + 1
    if tgt.get('occurrence') is not None:
        n = tgt['occurrence']
        if len(m) >= n:
            tgt['alignment'], tgt['bound'] = 'aligned', m[n - 1]
        else:
            tgt['alignment'], tgt['gap_reason'] = 'gap', f'occurrence {n} but only {len(m)} elements match'
    elif len(m) == 1:
        tgt['alignment'], tgt['bound'] = 'aligned', m[0]
    else:
        tgt['alignment'] = 'gap'
        tgt['gap_reason'] = 'no element on that page starts with the quote' if not m else f'{len(m)} elements match'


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
    if op == 'splitColumns':
        (hdr,) = by_role['header']
        if hdr in members:
            return 'invalid', 'header is also a member'
        return 'aligned', ''
    if op == 'markHeaderRow':
        (hdr,) = by_role['header']
        if rows[hdr]['header']:
            return 'superseded', 'row is already a header row'
        if rows[hdr]['rowgroup']:
            return 'invalid', 'row is a RowGroup'
        return 'aligned', ''
    raise ValueError(op)


def judge(ov):
    targets, op = ov['targets'], ov['operation']
    roles = [t['role'] for t in targets]
    need = {'markRowGroup': {'band': 1}, 'bandFromCell': {'band': 1}, 'joinRows': {'first': 1, 'next': 1},
            'markHeaderRow': {'header': 1}, 'splitColumns': {'header': 1}}[op]
    if (any(roles.count(r) != n for r, n in need.items()) or len(roles) != sum(need.values()) + roles.count('member')
            or (op in ('markRowGroup', 'bandFromCell', 'splitColumns') and roles.count('member') == 0)
            or (op in ('joinRows', 'markHeaderRow') and roles.count('member') > 0)):
        ov['status'], ov['note'] = 'invalid', f'targets {roles} do not fit {op}'
    elif any(t['alignment'] == 'gap' for t in targets):
        ov['status'], ov['note'] = 'gap', 'one or more targets not aligned'
    else:
        ov['status'], ov['note'] = check(op, targets, ov['band_label'])
    for t in targets:
        if 'bound' in t:
            t['bound'] = local(t['bound'])
            if not reresolve:
                t['same_id_as_ai'] = t['bound'] == t['ai_element']


KEEP = ('role', 'page', 'expected_class', 'quote_sha256', 'quote_length', 'occurrence', 'quote', 'ai_element')
overrides = []
if reresolve:
    for old in prop['overrides']:
        ov = {k: old[k] for k in ('section_id', 'override', 'operation', 'band_label', 'reason', 'column_boundary')
              if k in old}
        ov['previous'] = {'producer_commit': prop['producer_commit'], 'status': old['status']}
        ov['targets'] = []
        for t in old['targets']:
            tgt = {k: t[k] for k in KEEP if k in t}
            tgt['previous_bound'] = t.get('bound')
            bind(tgt)
            ov['targets'].append(tgt)
        judge(ov)
        overrides.append(ov)
    not_handled, errors = prop['not_handled'], prop['errors']
else:
    for sec in prop['sections']:
        for p in sec.get('proposals', []):
            op = p['operation']
            targets = []
            for t in p['targets']:
                q = norm(t['quote'])
                tgt = {'role': t['role'], 'page': t['page'], 'quote': q, 'quote_sha256': h(q), 'quote_length': len(key(q)),
                       'ai_element': t['element'],
                       'expected_class': t.get('class') or expected_classes(op, t['role'], t['element'])[0]}
                bind(tgt)
                targets.append(tgt)
            key_src = op + '|' + '|'.join(sorted(f"{t['role']}:{t['page']}:{t['quote_sha256']}:{t.get('occurrence')}"
                                                 for t in targets))
            ov = {'section_id': sec['section_id'], 'override': hashlib.sha256(key_src.encode()).hexdigest()[:12],
                  'operation': op, 'band_label': p['band_label'], 'reason': p['reason'], 'targets': targets}
            if 'column_boundary' in p:
                ov['column_boundary'] = p['column_boundary']
            judge(ov)
            overrides.append(ov)
    not_handled = [dict(n, section_id=s['section_id']) for s in prop['sections'] for n in s.get('not_handled', [])]
    errors = [s['section_id'] for s in prop['sections'] if 'error' in s]

result = {'pid': pid, 'transcription': T, 'producer_commit': producer, 'mode': 're-resolve' if reresolve else 'first',
          'input_file': str(prop_path), 'input_producer_commit': prop['producer_commit'], 'overrides': overrides,
          'not_handled': not_handled, 'errors': errors}
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False))
counts = {}
for o in overrides:
    counts[o['status']] = counts.get(o['status'], 0) + 1
print(pid, producer[:7], counts, 'not_handled', len(result['not_handled']))
