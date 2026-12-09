"""Checks for the csp-text test transcription. Each check prints PASS/FAIL or a list of differences to review."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pypdf
from rdflib import Dataset

from csp_transcribe import extract

pdf, pid, collections, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
doc = json.loads((out / f'{pid}_csp.json').read_text())
results = {}


def walk(nodes, path=()):
    for n in nodes:
        yield n, path
        for k in ('children', 'items'):
            if k in n:
                yield from walk(n[k], path + (n,))


all_nodes = list(walk(doc['front'] + doc['body'] + doc['appended']))

# C1 line accounting: every content line in exactly one block
used = []
if doc['cover']:
    used += doc['cover']['line_ids']
for n, _ in all_nodes:
    used += n.get('line_ids', [])
dupes = sorted({x for x in used if used.count(x) > 1})
missing = sorted(set(doc['content_line_ids']) - set(used), key=lambda s: tuple(map(int, s.split(':'))))
extra = sorted(set(used) - set(doc['content_line_ids']))
results['C1 line accounting'] = (not dupes and not missing and not extra,
                                 f"{len(doc['content_line_ids'])} content lines; missing {missing[:10]} "
                                 f"duplicated {dupes[:10]} extra {extra[:10]}")

# C2 page coverage
covered = set()
if doc['cover']:
    covered.add(1)
for n, _ in all_nodes:
    for k in ('pages', 'note_pages'):
        covered.update(n.get(k, []))
    for k in ('page', 'first_page', 'last_page'):
        if k in n:
            covered.add(n[k])
image_pages = sorted(p['page'] for p in doc['pages'] if p['image_only'])
covered.update(image_pages)
npages = len(doc['pages'])
results['C2 page coverage'] = (covered == set(range(1, npages + 1)),
                               f'{npages} pages; image pages {image_pages}; uncovered {sorted(set(range(1, npages + 1)) - covered)}')

# C3 numbered labels in printed order, no duplicates
labels = [n['label'] for n, _ in all_nodes if n.get('kind') == 'section' and n.get('label') and not n.get('scoped')]
scoped = [n['label'] for n, _ in all_nodes if n.get('kind') == 'section' and n.get('scoped')]
keys = [tuple(int(x) for x in l.split('.')) for l in labels]
order_ok = all(a < b for a, b in zip(keys, keys[1:]))
results['C3 label order'] = (order_ok and len(set(labels)) == len(labels),
                             f'{len(labels)} numbered sections; {len(scoped)} in restarted numbering scopes')

# C4 SoA box inside the soa-tables table; activity rows on box pages
ds = Dataset()
ds.parse(out / f'{pid}_csp_structure.trig', format='trig')
reg = {r.split(',')[1]: r.split(',') for r in (collections / 'register.csv').read_text().splitlines()[1:]}
coll = reg[pid][0]
ds.parse(collections / f'collections/{coll}/protocols/{pid}/soa-tables/rdf/{pid}_facts.trig', format='trig')
P = """PREFIX ct: <https://kerfors.github.io/doc-transcript/id/terms/> PREFIX st: <https://kerfors.github.io/soa-tables/id/terms/>
PREFIX dct: <http://purl.org/dc/terms/> PREFIX doco: <http://purl.org/spar/doco/> """


def pn(iri):
    return int(str(iri).rsplit('/', 1)[1])


rows = list(ds.query(P + """SELECT ?box ?t ?bf ?bl ?tf ?tl WHERE {
  GRAPH ?g1 { ?box a ct:TableBox ; dct:hasPart ?t . { ?box ct:firstPage ?bf ; ct:lastPage ?bl } UNION
              { ?box ct:onPage ?bf . BIND(?bf AS ?bl) } }
  GRAPH ?g2 { ?t a st:SourceTable ; st:firstPage ?tf ; st:lastPage ?tl } }"""))
c4 = []
bad = []
for r in rows:
    bf, bl, tf, tl = pn(r.bf), pn(r.bl), pn(r.tf), pn(r.tl)
    act = sorted({pn(x.p) for x in ds.query(P + f"""SELECT ?p WHERE {{ GRAPH ?g {{ ?a a st:SourceActivityRow ;
              dct:isPartOf <{r.t}> ; st:onPage ?p }} }}""")})
    c4.append((str(r.box).rsplit('/', 1)[1], str(r.t).rsplit('/', 1)[1], (bf, bl), (tf, tl), act))
# one table may be split over several boxes: each box inside the table pages, activity rows inside the boxes together
box_pages = {}
for box, t, (bf, bl), (tf, tl), act in c4:
    box_pages.setdefault(t, set()).update(range(bf, bl + 1))
for e in c4:
    box, t, (bf, bl), (tf, tl), act = e
    if not (tf <= bf and bl <= tl and set(act) <= box_pages[t]):
        bad.append(e)
n_soa = len(list(ds.query(P + "SELECT ?t WHERE { GRAPH ?g { ?t a st:SourceTable } }")))
results['C4 SoA boxes vs soa-tables'] = (len(box_pages) == n_soa and not bad,
                                        f'{len(box_pages)} of {n_soa} soa-tables tables linked: {c4}')

# C5 printed headings vs TOC vs bookmarks
label_of_page = {p['page']: p['printed_label'] for p in doc['pages']}
phys_of_label = {v: k for k, v in label_of_page.items() if v}
printed = {}
for n, _ in all_nodes:
    if n.get('kind') == 'section' and n.get('label') and not n.get('scoped'):
        printed[n['label']] = (n['title'], n['first_page'])
toc = {}
for n, _ in all_nodes:
    if n.get('kind') == 'toc_entry' and n.get('label'):
        toc[n['label']] = (n['title'], phys_of_label.get(n['printed_page']))
reader = pypdf.PdfReader(str(pdf))
bookmarks = {}


def bm(items):
    for it in items:
        if isinstance(it, list):
            bm(it)
            continue
        m = re.match(r'^(\d+(?:\.\d+)*)\.?\s+(\D.*)$', it.title.strip())
        if m:
            bookmarks[m.group(1)] = (m.group(2).strip(), reader.get_destination_page_number(it) + 1)


bm(reader.outline)


def norm(s):
    return re.sub(r'\s+', ' ', s or '').strip().rstrip('.').lower()


diffs = []
for lab in sorted(set(printed) | set(toc) | set(bookmarks), key=lambda l: tuple(map(int, l.split('.')))):
    pr, tc, bk = printed.get(lab), toc.get(lab), bookmarks.get(lab)
    issues = []
    if pr is None:
        issues.append('not printed as heading')
    if tc is None:
        issues.append('not in TOC')
    if bk is None:
        issues.append('no bookmark')
    titles = {norm(x[0]) for x in (pr, tc, bk) if x}
    if len(titles) > 1:
        issues.append('titles differ: ' + ' | '.join(f'{src}={x[0]!r}' for src, x in
                                                    (('print', pr), ('toc', tc), ('bookmark', bk)) if x))
    pages = {x[1] for x in (pr, tc, bk) if x}
    if len(pages) > 1:
        issues.append('pages differ: ' + ', '.join(f'{src}=p{x[1]}' for src, x in
                                                 (('print', pr), ('toc', tc), ('bookmark', bk)) if x))
    if issues:
        diffs.append((lab, issues))
results['C5 headings / TOC / bookmarks'] = (not diffs, f'{len(printed)} printed, {len(toc)} TOC, {len(bookmarks)} bookmarks')

# C6 determinism: rebuild and compare sorted N-Quads (skipped when SKIP_C6 is set)
import os
if not os.environ.get('SKIP_C6'):
    before = {n: (out / f'{pid}_csp_{n}.nq').read_text() for n in ('structure', 'text')}
    tmp = out / '_rebuild'
    subprocess.run([sys.executable, 'run.py', str(pdf), pid, str(collections), str(tmp)], check=True,
                   capture_output=True)
    after = {n: (tmp / f'{pid}_csp_{n}.nq').read_text() for n in ('structure', 'text')}
    results['C6 rebuild identical'] = (before == after, 'sorted N-Quads, structure and text')

# C7 verbatim (d2d): every anchor's quoted text is on its page in an independent text layer (pypdf),
# compared with all whitespace removed (the two extractors space words differently)
tds = Dataset()
tds.parse(out / f'{pid}_csp_text.trig', format='trig')
OAQ = """PREFIX oa: <http://www.w3.org/ns/oa#> PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
SELECT ?a ?page ?exact WHERE { GRAPH ?g { ?a oa:hasSelector ?f . ?f rdf:value ?page ; oa:refinedBy ?q .
  ?q oa:exact ?exact } }"""
def vnorm(t):
    # check-side normalisation: whitespace removed (extractors space words differently) and private-use glyphs
    # (U+E000-U+F8FF, e.g. Symbol-font bullets) removed (extractors decode them differently); on both sides
    # private-use codes U+F0xx first read as Symbol encoding, as extract.printed_chars does for Symbol fonts
    return re.sub(r'[\s\ue000-\uf8ff]', '', t.translate(extract.SYMBOL_PUA))


page_text = {i: vnorm(pg.extract_text() or '') for i, pg in enumerate(reader.pages, start=1)}
anchors = list(tds.query(OAQ))
misses = []
for r in anchors:
    n = int(str(r.page).split('=')[1])
    if vnorm(str(r.exact)) not in page_text[n]:
        misses.append((str(r.a).split('/el/')[1], n, str(r.exact)[:60]))
box_content = set()
for n, _ in all_nodes:
    if n.get('kind') in ('table', 'figure'):
        box_content |= set(n['line_ids']) - set(n.get('note_lids', [])) - set(n.get('caption_lids', [n.get('caption_lid')]))
checked = {lid: t for lid, t in doc['line_text'].items() if lid not in box_content}
line_miss = [(lid, t) for lid, t in checked.items() if vnorm(t) and vnorm(t) not in page_text[int(lid.split(':')[0])]]
results['C7 verbatim, lines (pypdf text layer)'] = (not line_miss,
    f"{len(checked)} lines outside table/figure boxes; not found {len(line_miss)}")
results['C7b verbatim, anchors (lines joined per page)'] = (not misses,
    f'{len(anchors)} anchors; not found {len(misses)} (reading order differs between extractors)')

# C8 tables (csp_transcribe/tables.py): T1-T4 per transcribed table; box ids and failed checks only, no text
tabs = [r for r in json.loads((out / f'{pid}_tables.json').read_text()) if r['kind'] == 'table']
tab_fails = {r['box']: [k.split()[0] for k, (ok, d) in r['checks'].items() if not ok] for r in tabs}
tab_fails = {b: f for b, f in tab_fails.items() if f}
results['C8 tables T1-T4'] = (not tab_fails, f'{len(tabs)} tables; all four checks pass on {len(tabs) - len(tab_fails)}')

summary = {
    'results': {k: {'pass': bool(ok), 'detail': d} for k, (ok, d) in results.items()},
    'c5_diffs': [[lab, iss] for lab, iss in diffs],
    'c7_line_misses': [lid for lid, _ in line_miss],
    'review': doc['review'],
    'counts': {'pages': npages, 'numbered_sections': len(labels), 'scoped_sections': len(scoped), 'toc_entries': len(toc), 'bookmarks': len(bookmarks),
               'content_lines': len(doc['content_line_ids']), 'printed_page_labels': sum(1 for p in doc['pages'] if p['printed_label']),
               'cover': bool(doc['cover']), 'appended_pages': len(doc['appended'])},
    'soa_links': c4,
    'table_check_fails': tab_fails,
}
(out / f'{pid}_checks.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str))

for k, (ok, detail) in results.items():
    print(f"{'PASS' if ok else 'FAIL'}  {k}: {detail}")
print('\nC5 differences to review:')
for lab, issues in diffs:
    print(f'  {lab}: ' + '; '.join(issues))
print('\nreview items from extraction:', doc['review'])
print('\nC7 lines not found:')
for m in line_miss[:15]:
    print('  ', m)
print('C7b anchors not found (first 8):')
for m in misses[:8]:
    print('  ', m)
