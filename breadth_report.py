"""Collect OUT_DIR/*.status.json and checks into OUT_DIR/results.csv.

    python3 breadth_report.py OUT_DIR
"""
import json, csv, glob, collections, sys
from pathlib import Path
OUT = Path(sys.argv[1])
rows = []
for st in sorted(glob.glob(str(OUT / '*.status.json'))):
    s = json.load(open(st)); pid = s['protocol']
    r = {'protocol': pid, 'collection': s['collection'], 'status': s['status'], 'error': s['error']}
    cj = OUT / pid / f'{pid}_checks.json'
    if cj.exists():
        c = json.load(open(cj))
        for k, v in c['results'].items():
            r[k.split()[0]] = 'pass' if v['pass'] else 'FAIL'
        r.update(c['counts'])
        r['c5_diffs'] = len(c['c5_diffs']); r['c7_line_misses'] = len(c['c7_line_misses'])
        r['review'] = len(c['review'])
        r['restart_scopes'] = sum(1 for x in c['review'] if 'numbering restarts' in x['issue'])
        r['unmapped_glyph_lines'] = sum(1 for x in c['review'] if 'unmapped glyphs' in x['issue'])
        r['soa_tables'] = c['results']['C4']['detail'].split(':')[0] if 'C4' in c['results'] else ''
        cj4 = [k for k in c['results'] if k.startswith('C4')][0]
        r['soa_linked'] = c['results'][cj4]['detail'].split(':')[0]
    rows.append(r)
keys = []
for r in rows:
    for k in r:
        if k not in keys: keys.append(k)
with open(OUT / 'results.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
ok = [r for r in rows if r['status'] == 'ok']
print('protocols', len(rows), '| completed', len(ok), '| statuses', collections.Counter(r['status'] for r in rows))
for c in ('C1', 'C2', 'C3', 'C4', 'C5', 'C7', 'C7b'):
    print(f'  {c}: pass {sum(1 for r in ok if r.get(c) == "pass")} / {len(ok)}')
print('  printed page labels found on most pages:', sum(1 for r in ok if r['printed_page_labels'] >= 0.8 * r['pages']), '/', len(ok))
print('  cover page detected:', sum(1 for r in ok if r['cover']), '| appended pages:', sum(1 for r in ok if r['appended_pages']))
print('  protocols with restarted numbering scopes:', sum(1 for r in ok if r['restart_scopes']), '| with unmapped glyph lines:', sum(1 for r in ok if r['unmapped_glyph_lines']))
print('  no bookmarks:', sum(1 for r in ok if r['bookmarks'] == 0), '| no TOC entries:', sum(1 for r in ok if r['toc_entries'] == 0))
print()
print(f"{'protocol':13} {'coll':6} {'pg':>4} {'sec':>4} {'toc':>4} {'bm':>4} C1   C2   C3   C4   C5   C7   {'c5d':>4} {'c7m':>4} {'scp':>3} soa")
for r in ok:
    print(f"{r['protocol']:13} {r['collection'][:6]:6} {r['pages']:>4} {r['numbered_sections']:>4} {r['toc_entries']:>4} {r['bookmarks']:>4} "
          f"{r.get('C1','-'):4} {r.get('C2','-'):4} {r.get('C3','-'):4} {r.get('C4','-'):4} {r.get('C5','-'):4} {r.get('C7','-'):4} "
          f"{r['c5_diffs']:>4} {r['c7_line_misses']:>4} {r['restart_scopes']:>3} {r['soa_linked']}")
