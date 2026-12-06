"""AI checker: a model reads each selected section of the transcript against page images and pypdf page text,
and returns suspected faults. Review step only: never writes to the structure or text graph.

    python3 ai_check.py PDF PID GRAPH_DIR OUT_DIR SECTION_TITLE_REGEX [PROMPT_FILE]

SECTION_TITLE_REGEX may be @FILE instead: a file with one section IRI per line (sections chosen by a script).
PROMPT_FILE defaults to prompts/ai_check_v2.md.

GRAPH_DIR holds {pid}_csp_structure.trig, {pid}_csp_text.trig and {pid}_csp.json from run.py.
Writes OUT_DIR/{pid}_ai_review.json. Output contains protocol text: keep it out of public repositories.
"""
import base64
import datetime
import hashlib
import json
import os
import re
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
PROMPT = Path(sys.argv[6]).resolve() if len(sys.argv) > 6 else Path(__file__).resolve().parent / 'prompts' / 'ai_check_v2.md'
DPI = 100
CT = 'https://kerfors.github.io/doc-transcript/id/terms/'
P = f'PREFIX ct: <{CT}> PREFIX dct: <http://purl.org/dc/terms/> '

Kind = Literal['image_page_content', 'numbered_paragraphs', 'nesting', 'footnote_in_flow',
               'non_section_content', 'redaction', 'lost_glyphs', 'superscript_flattened', 'other',
               'table_content_missing', 'table_header', 'table_band', 'table_row_split', 'table_cell_content']


class Finding(BaseModel):
    element: str
    kind: Kind
    evidence_quote: str
    evidence_page: int
    expected: str
    confidence: Literal['high', 'medium', 'low']


class Review(BaseModel):
    findings: List[Finding]


def local(iri):
    return iri.rsplit('/csp-text-v1/', 1)[1]


def page_no(term):
    return int(term.value.rsplit('/page/', 1)[1])


def norm(s):
    return re.sub(r'[^0-9a-z]', '', s.lower())


pdf, pid, gdir, out, title_re = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5]
out.mkdir(parents=True, exist_ok=True)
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

if title_re.startswith('@'):
    sections = Path(title_re[1:]).read_text().split()
else:
    sections = [r['sec'].value for r in store.query(P + f"""SELECT ?sec WHERE {{ GRAPH ?g {{ ?sec a ct:Section ;
        dct:title ?t . FILTER(REGEX(?t, {json.dumps(title_re)}, "i")) }} }} ORDER BY ?sec""")]
if not sections:
    raise SystemExit(f'no section title matches {title_re}')

reader = pypdf.PdfReader(str(pdf))
pdftext = {i + 1: (pg.extract_text() or '') for i, pg in enumerate(reader.pages)}
client = anthropic.Anthropic(api_key=os.environ['DOC_TRANSCRIPT_API_KEY'], base_url='https://api.anthropic.com')
system = PROMPT.read_text()
prompt_sha = hashlib.sha256(PROMPT.read_bytes()).hexdigest()
HERE = Path(__file__).resolve().parent
checker_commit = subprocess.check_output(['git', '-C', str(HERE), 'rev-parse', 'HEAD'], text=True).strip()
dirty = subprocess.check_output(['git', '-C', str(HERE), 'status', '--porcelain', '--untracked-files=no'],
                                text=True).strip()


def tree(sec):
    rows = {}
    q = P + """SELECT ?e ?parent ?pos ?t ?marker ?label ?title ?p ?f ?l ?txt ?header ?rheader ?colspan ?rowspan ?cont ?join ?empty ?status
      WHERE {
      GRAPH ?g { { ?e dct:isPartOf+ ?sec ; dct:isPartOf ?parent } UNION { ?e a ct:ImagePage ; ct:withinSection ?sec .
                 BIND(?sec AS ?parent) } UNION { BIND(?sec AS ?e) }
        ?e a ?t . FILTER(STRSTARTS(STR(?t), "%s"))
        OPTIONAL { ?e ct:position ?pos } OPTIONAL { ?e ct:marker ?marker } OPTIONAL { ?e ct:label ?label }
        OPTIONAL { ?e dct:title ?title } OPTIONAL { ?e ct:onPage ?p } OPTIONAL { ?e ct:firstPage ?f ; ct:lastPage ?l }
        OPTIONAL { ?e ct:isHeader ?header } OPTIONAL { ?e ct:isRepeatedHeader ?rheader } OPTIONAL { ?e ct:colSpan ?colspan }
        OPTIONAL { ?e ct:rowSpan ?rowspan } OPTIONAL { ?e ct:continuesRow ?cont } OPTIONAL { ?e ct:joinsRow ?join }
        OPTIONAL { ?e ct:printedEmpty ?empty }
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
        if r['join'] is not None:
            row['join'] = local(r['join'].value)
        if r['status'] is not None:
            row['status'] = r['status'].value.rsplit('TranscriptStatus-', 1)[1]
        if r['p'] is not None:
            row['pages'].add(page_no(r['p']))
        if r['f'] is not None:
            row['pages'].update(range(page_no(r['f']), page_no(r['l']) + 1))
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
        for k, name in (('colspan', 'colspan'), ('rowspan', 'rowspan'), ('cont', 'continues_row'), ('join', 'joins_row'),
                        ('status', 'status')):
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
for sec in sections:
    rows = tree(sec)
    pages = span(rows)
    transcript = render(rows, sec)
    content = [{'type': 'text', 'text': f'SECTION [{local(sec)}]\n\nTRANSCRIPT\n{transcript}\n\nPAGE TEXT\n' +
                '\n'.join(f'--- page {p}{" (image-only page, no text layer)" if p in image_only else ""} ---\n{pdftext[p]}'
                          for p in pages)}]
    with tempfile.TemporaryDirectory() as tmp:
        for p in pages:
            content.append({'type': 'text', 'text': f'PAGE IMAGE {p}'})
            content.append({'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': image(p, tmp)}})
    resp = client.messages.parse(model=MODEL, max_tokens=16000, system=system, output_config={'effort': EFFORT},
                                 messages=[{'role': 'user', 'content': content}], output_format=Review)
    rec = {'section': sec, 'section_id': local(sec), 'pages': pages, 'input_elements': [rows[e]['id'] for e in rows],
           'stop_reason': resp.stop_reason, 'served_by': resp.model, 'request_id': resp._request_id,
           'usage': resp.usage.to_dict(), 'accepted': [], 'rejected': []}
    if resp.stop_reason != 'end_turn' or resp.parsed_output is None:
        rec['error'] = 'no parsed output'
        records.append(rec)
        print(pid, local(sec), 'NO OUTPUT', resp.stop_reason)
        continue
    ids = {rows[e]['id'] for e in rows}
    for f in resp.parsed_output.findings:
        d = f.model_dump()
        if d['element'] not in ids:
            d['reject_reason'] = 'element id not in section'
        elif d['evidence_page'] not in pages:
            d['reject_reason'] = 'page not in span'
        elif d['evidence_page'] in image_only or not pdftext[d['evidence_page']].strip():
            d['quote_check'] = 'image-only page, not verifiable from text'
        elif norm(d['evidence_quote']) not in norm(pdftext[d['evidence_page']]):
            d['reject_reason'] = 'quote not in pypdf text of cited page'
        else:
            d['quote_check'] = 'found in pypdf text of cited page'
        (rec['rejected'] if 'reject_reason' in d else rec['accepted']).append(d)
    records.append(rec)
    print(pid, local(sec), f'pages {pages[0]}-{pages[-1]}', f"accepted {len(rec['accepted'])} rejected {len(rec['rejected'])}")

result = {'pid': pid, 'run_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
          'model': MODEL, 'effort': EFFORT, 'prompt_file': str(PROMPT.relative_to(HERE)) if PROMPT.is_relative_to(HERE) else str(PROMPT),
          'prompt_sha256': prompt_sha, 'checker_commit': checker_commit, 'checker_tree_dirty': bool(dirty),
          'image_dpi': DPI, 'section_title_regex': title_re, 'transcription': meta['tr'].value,
          'producer_commit': meta['pc'].value, 'collections_commit': meta['cc'].value, 'pdf_sha256': sha,
          'sections': records}
(out / f'{pid}_ai_review.json').write_text(json.dumps(result, indent=1, ensure_ascii=False))
