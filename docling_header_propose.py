"""Header-row proposals from Docling: for table boxes where Docling marks the cells of our first row as column header
and the bold rule did not, propose one markHeaderRow override per box. Proposal step only; override_align.py binds it
and a person reviews it (override_write.py, review sheet).

    python3 docling_header_propose.py PID GRAPH_DIR DOCLING_JSON DOCLING_VERSION BOXES OUT_DIR

GRAPH_DIR holds {pid}_csp_structure.trig, {pid}_csp_text.trig and {pid}_tables.json at the producer commit to
propose on. DOCLING_JSON is the Docling output the comparison read (its sha256 is recorded). BOXES is a comma list
of table box ids (from the comparison, result 'header = our row 1', row 1 not a band). The target is the box's first
row on its first page; the quote is the start of that row's first cell with text.
Writes OUT_DIR/{pid}_proposal.json (same shape as override_propose.py, with tool fields instead of prompt fields).
Contains protocol text (quotes): keep it out of public repositories.
"""
import datetime
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
HERE = Path(__file__).resolve().parent

pid, gdir, docling_p, version, boxes, out = (sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4],
                                             sys.argv[5].split(','), Path(sys.argv[6]))
ds = Dataset(default_union=True)
ds.parse(gdir / f'{pid}_csp_structure.trig', format='trig')
ds.parse(gdir / f'{pid}_csp_text.trig', format='trig')
tr = next(ds.subjects(RDF.type, CT.Transcription))
T = str(tr)
base = T.rsplit('/csp-text-v1', 1)[0] + '/el/'
sections = []
for box in boxes:
    b = URIRef(base + box)
    if (b, RDF.type, CT.TableBox) not in ds:
        raise SystemExit(f'{box}: not a table box of {pid}')
    rows = sorted((r for r in ds.subjects(DCTERMS.isPartOf, b) if (r, RDF.type, CT.TableRow) in ds),
                  key=lambda r: int(ds.value(r, CT.position)))
    row = rows[0]
    if ds.value(row, CT.isHeader) is not None or (row, RDF.type, CT.RowGroup) in ds:
        raise SystemExit(f'{box}: first row is already a header or a band')
    cells = sorted(ds.subjects(DCTERMS.isPartOf, row), key=lambda c: int(ds.value(ds.value(c, CT.inColumn), CT.position)))
    quote = next(re.sub(r'\s+', ' ', str(ds.value(c, CT.text))).strip() for c in cells
                 if re.search(r'[A-Za-z0-9]', str(ds.value(c, CT.text) or '')))
    page = int(str(ds.value(row, CT.onPage)).rsplit('/page/', 1)[1])
    sections.append({'section_id': str(ds.value(b, CT.withinSection))[len(base):], 'request_id': box,
                     'section': str(ds.value(b, CT.withinSection)),
                     'proposals': [{'operation': 'markHeaderRow', 'band_label': '',
                                    'targets': [{'role': 'header', 'element': str(row)[len(base):], 'page': page,
                                                 'quote': quote}],
                                    'reason': 'Docling marks the cells of this row as column header; printed non-bold, '
                                              'so the bold rule did not.'}],
                     'not_handled': []})
prop = {'pid': pid, 'transcription': T, 'producer_commit': str(ds.value(tr, CT.producerCommit)),
        'model': f'docling-{version}', 'run_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'tool_output_sha256': hashlib.sha256(docling_p.read_bytes()).hexdigest(),
        'proposer_commit': subprocess.check_output(['git', '-C', str(HERE), 'rev-parse', 'HEAD'], text=True).strip(),
        'sections': sections}
out.mkdir(parents=True, exist_ok=True)
(out / f'{pid}_proposal.json').write_text(json.dumps(prop, indent=1, ensure_ascii=False))
print(pid, 'proposals', len(sections))
