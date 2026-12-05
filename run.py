"""Build the csp-text transcription for one protocol (TEST)."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset

from csp_transcribe import extract, mint, rdf

pdf = Path(sys.argv[1])
pid = sys.argv[2]
collections = Path(sys.argv[3])
out = Path(sys.argv[4])
out.mkdir(parents=True, exist_ok=True)

sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
reg = [l.split(',') for l in (collections / 'register.csv').read_text().splitlines()]
head, rows = reg[0], [dict(zip(reg[0], r)) for r in reg[1:]]
row = [r for r in rows if r['protocol_key'] == pid]
if len(row) != 1 or row[0]['sha256'] != sha:
    raise SystemExit(f'register mismatch for {pid}: file sha256 {sha}')
row = row[0]
commit = subprocess.check_output(['git', '-C', str(collections), 'rev-parse', 'HEAD'], text=True).strip()
here = Path(__file__).resolve().parent
if subprocess.check_output(['git', '-C', str(here), 'status', '--porcelain', '--untracked-files=no'], text=True).strip():
    raise SystemExit('doc-transcript has uncommitted changes: commit first, so the graph can name its producer commit')
producer = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()
trig = collections / f"collections/{row['collection']}/protocols/{pid}/soa-tables/rdf/{pid}_facts.trig"

doc = extract.build(pdf)
minter = mint.mint(doc)
doc['mint_notes'] = minter.notes
doc['sha256'] = sha
(out / f'{pid}_csp.json').write_text(json.dumps(doc, indent=1, ensure_ascii=False))

soa = rdf.soa_tables_info(trig, commit)
ds, links = rdf.build_graphs(doc, sha, row['study_iri'], soa, producer)
for g in ds.graphs():
    if not len(g):
        continue
    name = 'text' if str(g.identifier).endswith('/text') else 'structure'
    one = Dataset()
    for p, ns in ds.namespaces():
        one.bind(p, ns)
    og = one.graph(g.identifier)
    for t in g:
        og.add(t)
    one.serialize(destination=out / f'{pid}_csp_{name}.trig', format='trig')
    nq = sorted(l for l in one.serialize(format='nquads').splitlines() if l.strip())
    (out / f'{pid}_csp_{name}.nq').write_text('\n'.join(nq) + '\n')
    print(name, len(g), 'triples')
print('soa links', links)
print('mint notes', minter.notes)
