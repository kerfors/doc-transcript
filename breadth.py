"""Breadth run (TEST): transcript step + checks (no C6) on every register protocol with a soa-tables graph.
One process per protocol, N in parallel. Writes breadth/{pid}/ and breadth/results.csv."""
import csv, hashlib, json, subprocess, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STC = Path('/home/claude/stc'); DL = Path('/home/claude/dl'); OUT = Path('/home/claude/csp/breadth')
OUT.mkdir(exist_ok=True)
rows = [r for r in csv.DictReader(open(STC / 'register.csv')) if not r['excluded_reason']]


def url_of(r):
    u = r['source_url']
    if 'github.com' in u and '/blob/' in u:
        u = u.replace('https://github.com/', 'https://raw.githubusercontent.com/').replace('/blob/', '/')
    return u


def one(r):
    pid = r['protocol_key']; t0 = time.time()
    res = {'protocol': pid, 'collection': r['collection'], 'status': '', 'error': '', 'seconds': 0}
    try:
        d = DL / pid; d.mkdir(exist_ok=True)
        pdf = d / 'file_of_record.pdf'
        if not pdf.exists():
            subprocess.run(['curl', '-sS', '-L', '-o', str(pdf), url_of(r)], check=True, timeout=300)
        sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if sha != r['sha256']:
            res['status'] = 'sha mismatch'; return res
        o = OUT / pid
        p = subprocess.run([sys.executable, 'run.py', str(pdf), pid, str(STC), str(o)], cwd='/home/claude/csp',
                           capture_output=True, text=True, timeout=1500)
        if p.returncode != 0:
            res['status'] = 'extract failed'; res['error'] = p.stderr.strip().splitlines()[-1][:300]; return res
        c = subprocess.run([sys.executable, 'checks.py', str(pdf), pid, str(STC), str(o)], cwd='/home/claude/csp',
                           capture_output=True, text=True, timeout=1500, env={'SKIP_C6': '1', 'PATH': '/usr/bin:/bin'})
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


with ThreadPoolExecutor(max_workers=int(sys.argv[1]) if len(sys.argv) > 1 else 2) as ex:
    results = list(ex.map(one, rows))
with open(OUT / 'run_status.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
print('DONE')
