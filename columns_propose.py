"""Column-split proposals: for a page where a two-column layout (for example "Objectives | Endpoints") was transcribed
as text, so that the lines of one element hold words of both columns side by side, propose one splitColumns override
per page. Proposal step only: override_align.py binds it and a person reviews it (override_write.py, review sheet).
The transcript is never changed; a reader of the override (oe_inputs.py) splits each member's printed lines at the
column boundary.

    python3 columns_propose.py PID PDF GRAPH_DIR HEADER [HEADER ...] OUT_DIR

GRAPH_DIR holds {pid}_csp_structure.trig, {pid}_csp_text.trig and {pid}_csp.json from run.py, at the producer commit
to propose on. Each HEADER is the local id of the element that prints the column headers on its page (a table row or
a heading, named by a person or AI from the page image). Program: the header's printed line is the line on its page
whose text is the header's text; the column boundary is the x of the widest gap between its characters. Members are
the elements on that page, printed below the header, with a printed line that has characters on both sides of the
boundary (table boxes and their rows are not members). Target quote = the start of the element's text.
Writes OUT_DIR/{pid}_proposal.json (same shape as docling_header_propose.py). Contains protocol text: keep it out of
public repositories.
"""
import datetime
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pdfplumber
from rdflib import Dataset, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF

from csp_transcribe import extract

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
HERE = Path(__file__).resolve().parent
QUOTE_LEN = 60
MEMBER_CLASSES = ('ListItem', 'Paragraph', 'BoxNote', 'Note', 'ListLead', 'LabelledItem')


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


def element_lines(doc):
    """Local element id -> printed line ids, from the csp.json build record (box notes by note_ids / note_groups)."""
    out = {}

    def walk(o):
        if isinstance(o, dict):
            if 'id' in o and 'line_ids' in o:
                out[o['id']] = o['line_ids']
            for i, lids in zip(o.get('note_ids') or [], o.get('note_groups') or []):
                out[i] = lids
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(doc)
    return out


def page_lines(pdf, page_no, doc):
    """Printed lines of one page as extract.read_pages makes them (content pages, x tolerance X_TOL), checked against
    the build record: a line whose text differs from csp.json line_text is not used."""
    p = pdf.pages[page_no - 1]
    extract.printed_chars(p)
    raw = [l for l in p.extract_text_lines(return_chars=True, x_tolerance=extract.X_TOL) if l['text'].strip()]
    return {f'{page_no}:{k}': l for k, l in enumerate(raw) if doc['line_text'].get(f'{page_no}:{k}') == l['text']}


def boundary(line):
    ch = [c for c in line['chars'] if c['text'].strip()]
    gap, x = max((ch[i + 1]['x0'] - ch[i]['x1'], ch[i + 1]['x0']) for i in range(len(ch) - 1))
    return round(x - 1.0, 1), round(gap, 1)


def two_sided(line, x):
    ch = [c for c in line['chars'] if c['text'].strip()]
    return any(c['x1'] <= x for c in ch) and any(c['x0'] >= x for c in ch)


def main():
    pid, pdf_p, gdir, headers, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:-1], Path(sys.argv[-1])
    ds = Dataset(default_union=True)
    ds.parse(gdir / f'{pid}_csp_structure.trig', format='trig')
    ds.parse(gdir / f'{pid}_csp_text.trig', format='trig')
    doc = json.loads((gdir / f'{pid}_csp.json').read_text())
    tr = next(ds.subjects(RDF.type, CT.Transcription))
    T = str(tr)
    base = T.rsplit('/csp-text-v1', 1)[0] + '/el/'
    lids_of = element_lines(doc)

    def text_of(e):
        if (e, RDF.type, CT.TableRow) in ds:
            cells = sorted(ds.subjects(DCTERMS.isPartOf, e),
                           key=lambda c: int(ds.value(ds.value(c, CT.inColumn), CT.position)))
            return norm(' '.join(str(ds.value(c, CT.text) or '') for c in cells))
        if (e, RDF.type, CT.Section) in ds:
            return norm(f"{ds.value(e, DCTERMS.identifier) or ''} {ds.value(e, DCTERMS.title) or ''}")
        return norm(str(ds.value(e, CT.text) or ''))

    def page_of(e):
        return int(str(ds.value(e, CT.onPage)).rsplit('/page/', 1)[1])

    sections, geometry = [], []
    with pdfplumber.open(pdf_p) as pdf:
        for hid in headers:
            h = URIRef(base + hid)
            if ds.value(h, CT.onPage) is None:
                raise SystemExit(f'{hid}: not an element of {pid} with a page')
            pg = page_of(h)
            lines = page_lines(pdf, pg, doc)
            htxt = text_of(h)
            hl = [(k, l) for k, l in lines.items() if norm(l['text']) == htxt]
            if len(hl) != 1:
                raise SystemExit(f'{hid}: {len(hl)} printed lines on page {pg} read "{htxt}"')
            (hlid, hline), = hl
            x, gap = boundary(hline)
            members = []
            for e in sorted(set(ds.subjects(CT.onPage, URIRef(f'{T.rsplit("/csp-text-v1", 1)[0]}/page/{pg}'))), key=str):
                loc = str(e)[len(base):]
                cls = [str(c).rsplit('/', 1)[-1] for c in ds.objects(e, RDF.type)]
                if not set(cls) & set(MEMBER_CLASSES) or loc not in lids_of:
                    continue
                own = [lines[i] for i in lids_of[loc] if i in lines]
                if not own or min(l['top'] for l in own) <= hline['bottom']:
                    continue
                if any(two_sided(l, x) for l in own):
                    members.append((loc, [c for c in MEMBER_CLASSES if c in cls][0], text_of(e)))
            members.sort(key=lambda m: min(lines[i]['top'] for i in lids_of[m[0]] if i in lines))
            sec = ds.value(h, CT.withinSection) or ds.value(ds.value(h, DCTERMS.isPartOf), CT.withinSection)
            if (h, RDF.type, CT.Section) in ds:
                sec = h if sec is None else sec
            hcls = 'TableRow' if (h, RDF.type, CT.TableRow) in ds else 'Section'
            hquote = text_of(h) if hcls == 'Section' else norm(str(ds.value(sorted(
                ds.subjects(DCTERMS.isPartOf, h), key=lambda c: int(ds.value(ds.value(c, CT.inColumn), CT.position)))[0],
                CT.text)))
            targets = [{'role': 'header', 'element': hid, 'class': hcls, 'page': pg, 'quote': hquote}]
            targets += [{'role': 'member', 'element': m, 'class': c, 'page': pg, 'quote': t[:QUOTE_LEN]} for m, c, t in members]
            geometry.append({'header': hid, 'page': pg, 'header_line': hlid, 'column_boundary': x, 'gap': gap,
                             'members': [m for m, _, _ in members]})
            sections.append({'section_id': str(sec)[len(base):], 'request_id': f'{hid}-columns', 'section': str(sec),
                             'proposals': [{'operation': 'splitColumns', 'band_label': '', 'column_boundary': x,
                                            'targets': targets,
                                            'reason': f'Page {pg} prints two columns under the header "{htxt}"; the '
                                                      f'members\' printed lines hold words of both columns side by '
                                                      f'side (boundary x={x} pt, header gap {gap} pt).'}],
                             'not_handled': []})
    geo = json.dumps(geometry, indent=1).encode()
    prop = {'pid': pid, 'transcription': T, 'producer_commit': str(ds.value(tr, CT.producerCommit)),
            'model': 'columns_propose', 'run_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'tool_output_sha256': hashlib.sha256(geo).hexdigest(), 'geometry': geometry,
            'proposer_commit': subprocess.check_output(['git', '-C', str(HERE), 'rev-parse', 'HEAD'], text=True).strip(),
            'sections': sections}
    out.mkdir(parents=True, exist_ok=True)
    (out / f'{pid}_proposal.json').write_text(json.dumps(prop, indent=1, ensure_ascii=False))
    for gm in geometry:
        print(pid, 'page', gm['page'], 'boundary', gm['column_boundary'], 'members', gm['members'])


if __name__ == '__main__':
    main()
