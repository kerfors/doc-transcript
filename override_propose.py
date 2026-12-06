"""Override proposals: a model reads checker findings of one section with the transcript tree, page text and page
images, and proposes named override operations (table bands only in v1). Proposal step only: never writes to the
structure or text graph. The output is checked by override_align.py and reviewed by a person.

    python3 override_propose.py PDF PID GRAPH_DIR OUT_DIR FINDINGS_CSV PATTERN [PROMPT_FILE]

FINDINGS_CSV is a checker findings file with columns pid, section, element, kind, conf, page, quote, expected,
pattern; rows of PID with the given PATTERN are used, grouped by section.
GRAPH_DIR holds {pid}_csp_structure.trig, {pid}_csp_text.trig and {pid}_csp.json from run.py, built at the
producer commit the findings were made on.
Writes OUT_DIR/{pid}_proposal.json. Output contains protocol text: keep it out of public repositories.
"""
import base64
import csv
import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Literal

import anthropic
import pyoxigraph as ox
import pypdf
from pydantic import BaseModel

MODEL = 'claude-opus-5-5'
EFFORT = 'high'
HERE = Path(__file__).resolve().parent
PROMPT = Path(sys.argv[7]).resolve() if len(sys.argv) > 7 else HERE / 'prompts' / 'override_propose_v1.md'
DPI = 100
CT = 'https://kerfors.github.io/doc-transcript/id/terms/'
P = f'PREFIX ct: <{CT}> PREFIX dct: <http://purl.org/dc/terms/> '


class Target(BaseModel):
    role: Literal['band', 'member', 'first', 'next']
    element: str
    page: int
    quote: str


class Proposal(BaseModel):
    operation: Literal['markRowGroup', 'bandFromCell', 'joinRows']
    band_label: str
    targets: List[Target]
    reason: str


class NotHandled(BaseModel):
    element: str
    reason: str


class Answer(BaseModel):
    proposals: List[Proposal]
    not_handled: List[NotHandled]


def local(iri):
    return iri.rsplit('/csp-text-v1/', 1)[1]


def page_no(term):
    return int(term.value.rsplit('/page/', 1)[1])


pdf, pid, gdir, out, fcsv, pattern = (Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]),
                                      Path(sys.argv[5]), sys.argv[6])
out.mkdir(parents=True, exist_ok=True)
findings = [r for r in csv.DictReader(fcsv.open()) if r['pid'] == pid and r['pattern'] == pattern]
if not findings:
    raise SystemExit(f'no findings for {pid} with pattern {pattern} in {fcsv}')
store = ox.Store()
for name in ('structure', 'text'):
    store.load(path=str(gdir / f'{pid}_csp_{name}.trig'), format=ox.RdfFormat.TRIG)
doc = json.loads((gdir / f'{pid}_csp.json').read_text())
image_only = {p['page'] for p in doc['pages'] if p['image_only']}
npages = len(doc['pages'])

meta = next(iter(store.query(P + """SELECT ?tr ?pc ?cc WHERE { GRAPH ?g { ?tr a ct:Transcription ;
    ct:producerCommit ?pc ; ct:refersToCollectionsCommit ?cc } }""")))
sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
if sha not in meta['tr'].value:
    raise SystemExit(f'PDF sha256 {sha} is not the file of the transcript {meta["tr"].value}')
T = meta['tr'].value

reader = pypdf.PdfReader(str(pdf))
pdftext = {i + 1: (pg.extract_text() or '') for i, pg in enumerate(reader.pages)}
client = anthropic.Anthropic(api_key=os.environ['DOC_TRANSCRIPT_API_KEY'], base_url='https://api.anthropic.com')
system = PROMPT.read_text()
prompt_sha = hashlib.sha256(PROMPT.read_bytes()).hexdigest()
proposer_commit = subprocess.check_output(['git', '-C', str(HERE), 'rev-parse', 'HEAD'], text=True).strip()
dirty = subprocess.check_output(['git', '-C', str(HERE), 'status', '--porcelain', '--untracked-files=no'],
                                text=True).strip()


def tree(sec):
    rows = {}
    q = P + """SELECT ?e ?parent ?pos ?t ?marker ?label ?title ?p ?f ?l ?txt ?header ?rheader ?colspan ?rowspan ?cont ?empty ?status
      WHERE {
      GRAPH ?g { { ?e dct:isPartOf+ ?sec ; dct:isPartOf ?parent } UNION { ?e a ct:ImagePage ; ct:withinSection ?sec .
                 BIND(?sec AS ?parent) } UNION { BIND(?sec AS ?e) }
        ?e a ?t . FILTER(STRSTARTS(STR(?t), "%s"))
        OPTIONAL { ?e ct:position ?pos } OPTIONAL { ?e ct:marker ?marker } OPTIONAL { ?e ct:label ?label }
        OPTIONAL { ?e dct:title ?title } OPTIONAL { ?e ct:onPage ?p } OPTIONAL { ?e ct:firstPage ?f ; ct:lastPage ?l }
        OPTIONAL { ?e ct:isHeader ?header } OPTIONAL { ?e ct:isRepeatedHeader ?rheader } OPTIONAL { ?e ct:colSpan ?colspan }
        OPTIONAL { ?e ct:rowSpan ?rowspan } OPTIONAL { ?e ct:continuesRow ?cont } OPTIONAL { ?e ct:printedEmpty ?empty }
        OPTIONAL { ?e ct:transcriptStatus ?status } }
      OPTIONAL { GRAPH ?gt { ?e ct:text ?txt } } }""".replace('?sec', f'<{sec}>') % CT
    for r in store.query(q):
        e = r['e'].value
        row = rows.setdefault(e, {'id': local(e), 'classes': set(), 'pages': set()})
        row['classes'].add(r['t'].value[len(CT):])
        row['parent'] = local(r['parent'].value) if r['parent'] and e != sec else None
        for k in ('pos', 'marker', 'label', 'title', 'txt', 'header', 'rheader', 'colspan', 'rowspan', 'empty'):
            if r[k] is not None:
                row[k] = r[k].value
        if r['cont'] is not None:
            row['cont'] = local(r['cont'].value)
        if r['status'] is not None:
            row['status'] = r['status'].value.rsplit('TranscriptStatus-', 1)[1]
        if r['p'] is not None:
            row['pages'].add(page_no(r['p']))
        if r['f'] is not None:
            row['pages'].update(range(page_no(r['f']), page_no(r['l']) + 1))
    # cells and cell groups carry no page: they take the page of their row
    by_id = {r['id']: r for r in rows.values()}
    for r in rows.values():
        if not r['pages'] and r['classes'] & {'TableCell', 'CellGroup', 'ListItem'}:
            up = by_id.get(r['parent'])
            while up is not None and not up['pages']:
                up = by_id.get(up['parent'])
            if up is not None and up['classes'] & {'TableRow', 'TableCell', 'CellGroup'}:
                r['pages'] = set(up['pages'])
    return rows


def render(rows, sec):
    kids = {}
    for r in rows.values():
        kids.setdefault(r['parent'], []).append(r)
    lines = []

    def walk(node, depth):
        r = node
        pg = f"p{min(r['pages'])}" + (f"-{max(r['pages'])}" if len(r['pages']) > 1 else '') if r['pages'] else 'p?'
        bits = [f"[{r['id']}]", '+'.join(sorted(r['classes'])), pg]
        for k in ('marker', 'label'):
            if k in r:
                bits.append(f'{k}={r[k]!r}')
        for k, name in (('header', 'header'), ('rheader', 'repeated_header'), ('empty', 'printed_empty')):
            if k in r:
                bits.append(name)
        for k, name in (('colspan', 'colspan'), ('rowspan', 'rowspan'), ('cont', 'continues_row'), ('status', 'status')):
            if k in r:
                bits.append(f'{name}={r[k]}')
        text = r.get('title') or r.get('txt') or ''
        lines.append('  ' * depth + ' '.join(bits) + (f' | {text}' if text else ''))
        for c in sorted(kids.get(r['id'], []), key=lambda c: (int(c.get('pos', 0)), c['id'])):
            if c['classes'] != {'TableColumn'}:
                walk(c, depth + 1)

    walk(rows[sec], 0)
    return '\n'.join(lines)


def span(rows):
    pages = set().union(*(r['pages'] for r in rows.values()))
    lo, hi = max(1, min(pages) - 1), min(npages, max(pages) + 1)
    while lo - 1 >= 1 and lo - 1 in image_only:
        lo -= 1
    while hi + 1 <= npages and hi + 1 in image_only:
        hi += 1
    return list(range(lo, hi + 1))


def image(page, tmp):
    stem = Path(tmp) / f'p{page}'
    subprocess.run(['pdftoppm', '-r', str(DPI), '-png', '-singlefile', '-f', str(page), '-l', str(page), str(pdf), str(stem)],
                   check=True)
    return base64.standard_b64encode(stem.with_suffix('.png').read_bytes()).decode()


records = []
for sec_id in sorted({f['section'] for f in findings}):
    sec = f'{T}/{sec_id}'
    rows = tree(sec)
    if sec not in rows:
        raise SystemExit(f'section {sec_id} not in the transcript at producer commit {meta["pc"].value}')
    pages = span(rows)
    sec_findings = [f for f in findings if f['section'] == sec_id]
    flist = '\n'.join(f"- element [{f['element']}], kind {f['kind']}, page {f['page']}, quote {f['quote']!r}: {f['expected']}"
                      for f in sec_findings)
    content = [{'type': 'text', 'text': f'SECTION [{sec_id}]\n\nFINDINGS\n{flist}\n\nTRANSCRIPT\n{render(rows, sec)}\n\nPAGE TEXT\n' +
                '\n'.join(f'--- page {p}{" (image-only page, no text layer)" if p in image_only else ""} ---\n{pdftext[p]}'
                          for p in pages)}]
    with tempfile.TemporaryDirectory() as tmp:
        for p in pages:
            content.append({'type': 'text', 'text': f'PAGE IMAGE {p}'})
            content.append({'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': image(p, tmp)}})
    resp = client.messages.parse(model=MODEL, max_tokens=16000, system=system, output_config={'effort': EFFORT},
                                 messages=[{'role': 'user', 'content': content}], output_format=Answer)
    rec = {'section': sec, 'section_id': sec_id, 'pages': pages, 'findings': sec_findings,
           'stop_reason': resp.stop_reason, 'served_by': resp.model, 'request_id': resp._request_id,
           'usage': resp.usage.to_dict()}
    if resp.stop_reason != 'end_turn' or resp.parsed_output is None:
        rec['error'] = 'no parsed output'
        print(pid, sec_id, 'NO OUTPUT', resp.stop_reason)
    else:
        rec['proposals'] = [p.model_dump() for p in resp.parsed_output.proposals]
        rec['not_handled'] = [n.model_dump() for n in resp.parsed_output.not_handled]
        print(pid, sec_id, f"proposals {len(rec['proposals'])} not_handled {len(rec['not_handled'])}")
    records.append(rec)

result = {'pid': pid, 'run_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
          'model': MODEL, 'effort': EFFORT,
          'prompt_file': str(PROMPT.relative_to(HERE)) if PROMPT.is_relative_to(HERE) else str(PROMPT),
          'prompt_sha256': prompt_sha, 'proposer_commit': proposer_commit, 'proposer_tree_dirty': bool(dirty),
          'image_dpi': DPI, 'findings_file': str(fcsv), 'pattern': pattern, 'transcription': T,
          'producer_commit': meta['pc'].value, 'collections_commit': meta['cc'].value, 'pdf_sha256': sha,
          'sections': records}
(out / f'{pid}_proposal.json').write_text(json.dumps(result, indent=1, ensure_ascii=False))
