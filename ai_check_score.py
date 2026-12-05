"""Score AI checker review files against a hand reference set (pid + fault kind).

    python3 ai_check_score.py REFERENCE_JSON REVIEW_DIR OUT_CSV

Recall: share of reference (pid, kind) pairs with at least one accepted finding of that kind in that protocol.
Precision needs a reviewer: OUT_CSV lists every accepted finding (no protocol text) with a blank 'confirmed'
column to fill in, and whether its (pid, kind) is in the reference set.
"""
import csv
import json
import sys
from pathlib import Path

ref = json.loads(Path(sys.argv[1]).read_text())['findings']
reviews = {p.name.split('_')[0]: json.loads(p.read_text()) for p in sorted(Path(sys.argv[2]).glob('*_ai_review.json'))}
pairs = {(r['pid'], r['kind']) for r in ref}
missing = sorted({r['pid'] for r in ref} - set(reviews))
if missing:
    raise SystemExit(f'no review file for {missing}')

found = set()
rows = []
for pid, rv in reviews.items():
    for sec in rv['sections']:
        for i, f in enumerate(sec['accepted']):
            found.add((pid, f['kind']))
            rows.append({'pid': pid, 'section': sec['section_id'], 'n': i + 1, 'element': f['element'], 'kind': f['kind'],
                         'page': f['evidence_page'], 'confidence': f['confidence'],
                         'quote_check': f['quote_check'], 'in_reference': (pid, f['kind']) in pairs, 'confirmed': ''})
with open(sys.argv[3], 'w', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ['pid'])
    w.writeheader()
    w.writerows(rows)

hit = sorted(pairs & found)
miss = sorted(pairs - found)
kinds = sorted({k for _, k in pairs})
print(f'recall {len(hit)}/{len(pairs)} = {len(hit) / len(pairs):.0%}')
for k in kinds:
    n = sum(1 for p in pairs if p[1] == k)
    h = sum(1 for p in hit if p[1] == k)
    print(f'  {k:22s} {h}/{n}')
print('missed', miss)
print(f'accepted findings {len(rows)}; in reference (pid, kind) {sum(r["in_reference"] for r in rows)}; '
      f'rejected {sum(len(s["rejected"]) for rv in reviews.values() for s in rv["sections"])}')
