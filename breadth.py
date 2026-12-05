"""Breadth run: transcript step + checks on register protocols with a soa-tables graph.
One process per protocol, N in parallel. Writes OUT_DIR/{pid}/ and OUT_DIR/run_status.csv.

    python3 breadth.py COLLECTIONS_DIR PDF_DIR OUT_DIR WORKERS [PROTOCOLS_FILE]

PROTOCOLS_FILE: one protocol key per line (default: every register protocol not excluded).
SKIP_C6=1 in the environment skips the rebuild check (C6)."""
import os
import csv, hashlib, json, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
STC, DL, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
rows = [r for r in csv.DictReader(open(STC / 'register.csv')) if not r['excluded_reason']]
if len(sys.argv) > 5:
    wanted = [l.strip() for l in open(sys.argv[5]) if l.strip()]
    by_key = {r['protocol_key']: r for r in rows}
    missing = [k for k in wanted if k not in by_key]
    if missing:
        raise SystemExit(f'not in the register (or excluded): {missing}')
    rows = [by_key[k] for k in wanted]


def url_of(r):
    u = r['source_url']
    if 'github.com' in u and '/blob/' in u:
        u = u.replace('https://github.com/', 'https://raw.githubusercontent.com/').replace('/blob/', '/')
    return u


def one(r):
    pid = r['protocol_key']; t0 = time.time()
    res = {'protocol': pid, 'collection': r['collection'], 'status': '', 'error': '', 'seconds': 0}
    try:
        d = DL / pid; d.mkdir(parents=True, exist_ok=True)
        pdf = d / 'Prot_000.pdf'
        if not pdf.exists():
            subprocess.run(['curl', '-sS', '-L', '-o', str(pdf), url_of(r)], check=True, timeout=300)
        sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if sha != r['sha256']:
            res['status'] = 'sha mismatch'; return res
        o = OUT / pid
        p = subprocess.run([sys.executable, 'run.py', str(pdf), pid, str(STC), str(o)], cwd=HERE,
                           capture_output=True, text=True, timeout=1500)
        if p.returncode != 0:
            res['status'] = 'extract failed'; res['error'] = p.stderr.strip().splitlines()[-1][:300]; return res
        c = subprocess.run([sys.executable, 'checks.py', str(pdf), pid, str(STC), str(o)], cwd=HERE,
                           capture_output=True, text=True, timeout=1500, env=dict(os.environ))
        if c.returncode != 0:
            res['status'] = 'checks failed'; res['error'] = c.stderr.strip().splitlines()[-1][:300]; return res
        res['status'] = 'ok'
    except Exception as e:
        res['status'] = 'error'; res['error'] = repr(e)[:300]
    finally:
        res['seconds'] = round(time.time() - t0)
        (OUT / f'{pid}.status.json').write_text(json.dumps(res))
        print(pid, res['status'], res['seconds'], res['error'][:120], flush=True)
    return res


with ThreadPoolExecutor(max_workers=int(sys.argv[4])) as ex:
    results = list(ex.map(one, rows))
with open(OUT / 'run_status.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
print('DONE')
