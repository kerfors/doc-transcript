"""Table probe (TEST): transcribe the cells of ruled table boxes that soa-tables does not cover.

Code only, from the ruling lines (pdfplumber table finder), per table box of the csp transcript:
- grid per page: rows and columns as ruled; a cell spanning columns or rows is one cell with colSpan / rowSpan;
- header row: every non-empty cell printed bold; a header row reprinted at the top of a continuation page is kept
  and marked repeated (not a new data row);
- continued row (ct:continuesRow): the first data row on a continuation page continues the last data row before it
  when its first cell is printed empty, or starts with a lower-case word, a dash or sub-bullet, or a roman sub-item;
- band row (RowGroup): one cell spanning all columns, text printed (e.g. "Primary"); following rows belong to it;
- one-cell boxes holding one line are recorded as framed text, not as tables;
- borderless boxes (horizontal rules only, found by borderless.py): grid from borderless.grid; the box is marked
  ct:borderless and its bold cells ct:printedBold (context R4 reads them).
- a ruled box page that pdfplumber reads as one column with 2 or more rows (a frame and row rules, no inner vertical
  rules): columns from the text with borderless.grid inside the ruled area, kept when it finds 2 or more columns
  (recorded as text_column_pages).
Checks per table: T1 every character inside the ruled area lands in exactly one cell; T2 grid consistent (cells
inside the table, no overlaps); T3 each cell's text is on its page in an independent text layer (pypdf), else every
word is (order differs); T4 continuation pages have the same column count.
Graphs (provisional names, ct:): TableRow, TableColumn, TableCell, RowGroup, FramedText; cell text and anchors in the
text graph. Written to {pid}_csp_tables.trig / {pid}_csp_tables_text.trig with the same graph names as the transcript.
"""
import json
import re
import statistics
import sys
from pathlib import Path

import pdfplumber
import pypdf
from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF, XSD

from csp_transcribe import borderless, extract
from csp_transcribe.mint import Minter

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
OA = Namespace('http://www.w3.org/ns/oa#')
B = 'https://kerfors.github.io/soa-tables/id/'
# first cell of a continuation page's first data row that starts inside the row before: lower-case word (two or
# more letters, so 'fT3' is not one), dash or sub-bullet, or a roman sub-item marker
CONT_START = re.compile(r'^(?:[a-z]{2,}\b(?![A-Z0-9])|[\u2212\u2013\-\u25aa\u25e6o]\s|[ivx]{1,5}\.\s)')


def vnorm(t):
    return re.sub(r'[\s-]', '', t.translate(extract.SYMBOL_PUA))


def is_bold(fontname):
    return 'Bold' in fontname


def center_in(c, bb, tol=0.5):
    x = (c['x0'] + c['x1']) / 2
    y = (c['top'] + c['bottom']) / 2
    return bb[0] - tol <= x <= bb[2] + tol and bb[1] - tol <= y <= bb[3] + tol


def find_table(page, bbox):
    best = None
    for t in page.find_tables():
        d = sum(abs(a - b) for a, b in zip(t.bbox, bbox))
        if d < 4 and (best is None or d < best[0]):
            best = (d, t)
    return best[1] if best else None


def grid(table):
    """Cells as (row, col, rowspan, colspan, bbox) from pdfplumber rows; None = covered by a span."""
    rows = table.rows
    ncols = max(len(r.cells) for r in rows)
    col_x = [None] * ncols
    for r in rows:
        for j, c in enumerate(r.cells):
            if c is not None and col_x[j] is None:
                col_x[j] = (c[0], c[2])
    cells = []
    for i, r in enumerate(rows):
        for j, c in enumerate(r.cells):
            if c is None:
                continue
            cs = 1
            while j + cs < ncols and col_x[j + cs] is not None and c[2] > col_x[j + cs][0] + 1:
                cs += 1
            rs = 1
            while i + rs < len(rows) and rows[i + rs].cells[j] is None and \
                    rows[i + rs].bbox[1] < c[3] - 1:
                rs += 1
            cells.append((i, j, rs, cs, c))
    return cells, len(rows), ncols


def cell_text(page, bb, tol):
    chars = [c for c in page.chars if center_in(c, bb) and c['text'].strip()]
    sub = page.filter(lambda o: o.get('object_type') == 'char' and center_in(o, bb))
    text = sub.extract_text(x_tolerance=tol) or ''
    bold = bool(chars) and all(is_bold(c['fontname']) for c in chars)
    lines = []
    for l in sub.extract_text_lines(x_tolerance=tol, return_chars=True):
        cs = [c for c in l['chars'] if c['text'].strip()]
        lines.append((l['text'], bool(cs) and all(is_bold(c['fontname']) for c in cs)))
    return text.strip(), chars, bold, lines


BULLET = re.compile(r'^[\u2022\u25aa\u25cf\u2013\-\ue000-\uf8ff]\s*')


def cell_items(lines):
    """lines: [(text, all_bold)] of one cell. Bullet lines are items; a bold line that is not a bullet starts a new
    group (its label); other lines continue the item above, or are lead text before the first item.
    Returns {'lead', 'items', 'groups': [{'label', 'items'}]} or None when the cell has no bullet line."""
    lines = [(t, b) for t, b in lines if t.strip()]
    if not any(BULLET.match(t) for t, _ in lines):
        return None
    lead, groups = [], [{'label': None, 'items': []}]
    for t, bold in lines:
        if BULLET.match(t):
            groups[-1]['items'].append(BULLET.sub('', t).strip())
        elif bold:
            groups.append({'label': t.strip().rstrip(':'), 'items': []})
        elif groups[-1]['items']:
            groups[-1]['items'][-1] += ' ' + t.strip()
        elif groups[-1]['label'] is not None:
            groups[-1]['label'] += ' ' + t.strip()
        else:
            lead.append(t.strip())
    groups = [g for g in groups if g['label'] is not None or g['items']]
    return {'lead': ' '.join(lead), 'items': [i for g in groups for i in g['items']], 'groups': groups}


def transcribe(pdf_path, doc):
    pdf = pdfplumber.open(pdf_path)
    reader = pypdf.PdfReader(str(pdf_path))
    pypdf_text = {}
    out = []

    def walk(ns):
        for n in ns:
            if n.get('kind') == 'table':
                yield n
            yield from walk(n.get('children', []))

    for box in walk(doc['front'] + doc['body']):
        rec = {'box': box['id'], 'pages': box['pages'], 'caption': box.get('caption'), 'parts': [], 'checks': {},
               'kind': 'table'}
        if box.get('borderless_pages'):
            rec['borderless'] = True
        rows_all = []
        col_counts = []
        t1_total = t1_assigned = 0
        t2_bad = []
        t3_exact = t3_words = t3_missing = 0
        missing_examples = []
        prev_header = None
        for pg, *bbox in box['bboxes']:
            page = pdf.pages[pg - 1]
            extract.printed_chars(page)
            tol = 1.5
            if pg in box.get('borderless_pages', []):
                cells, nrows, ncols = borderless.grid(page, bbox, extract.X_TOL)
                tbox = bbox
            else:
                t = find_table(page, bbox)
                if t is None:
                    rec['parts'].append({'page': pg, 'error': 'table not found again'})
                    continue
                cells, nrows, ncols = grid(t)
                tbox = t.bbox
                if ncols == 1 and nrows >= 2 and borderless.words_in(page, tbox, extract.X_TOL):
                    # a ruled box without inner vertical rules: columns from the text, as in a borderless box
                    tc = borderless.grid(page, tbox, extract.X_TOL)
                    if tc[2] >= 2:
                        cells, nrows, ncols = tc
                        rec.setdefault('text_column_pages', []).append(pg)
            col_counts.append(ncols)
            region_chars = [c for c in page.chars if center_in(c, tbox) and c['text'].strip()]
            t1_total += len(region_chars)
            seen = {}
            if pg not in pypdf_text:
                pypdf_text[pg] = vnorm(reader.pages[pg - 1].extract_text() or '')
            page_rows = {}
            for (i, j, rs, cs, bb) in cells:
                if not (tbox[0] - 1 <= bb[0] and bb[2] <= tbox[2] + 1 and tbox[1] - 1 <= bb[1] and bb[3] <= tbox[3] + 1):
                    t2_bad.append((pg, i, j, 'outside table'))
                text, chars, bold, clines = cell_text(page, bb, tol)
                for c in chars:
                    k = (round(c['x0'], 2), round(c['top'], 2), c['text'])
                    seen[k] = seen.get(k, 0) + 1
                page_rows.setdefault(i, []).append({'col': j, 'rowspan': rs, 'colspan': cs, 'text': text, 'bold': bold,
                                                     'items': cell_items(clines),
                                                     'bbox': [round(v, 1) for v in bb]})
                if text:
                    v = vnorm(text)
                    if v in pypdf_text[pg]:
                        t3_exact += 1
                    elif all(vnorm(w) in pypdf_text[pg] for w in text.split() if vnorm(w)):
                        t3_words += 1
                    else:
                        t3_missing += 1
                        if len(missing_examples) < 3:
                            missing_examples.append((pg, i, j, text[:60]))
            covered = {}
            for (i, j, rs, cs, bb) in cells:
                for di in range(rs):
                    for dj in range(cs):
                        covered[(i + di, j + dj)] = covered.get((i + di, j + dj), 0) + 1
            for i in range(nrows):
                cnt = [covered.get((i, j), 0) for j in range(ncols)]
                if any(c != 1 for c in cnt):
                    t2_bad.append((pg, f'row {i} covers columns {cnt}'))
            t1_assigned += sum(1 for k, n in seen.items() if n == 1)
            if any(n > 1 for n in seen.values()):
                t2_bad.append((pg, 'char in two cells'))
            most = statistics.mode([len(v) for v in page_rows.values()]) if page_rows else 0
            for i in sorted(page_rows):
                cl = sorted(page_rows[i], key=lambda x: x['col'])
                nonempty = [c for c in cl if c['text']]
                # band: one non-empty cell, every other cell printed empty, more than one column; ruling fragments
                # may split the band into several grid cells (evidence: text in one cell only)
                band = (len(nonempty) == 1 and nonempty[0]['bold'] and ncols > 1
                        and (len(cl) > 1 or cl[0]['colspan'] == ncols))
                # band also when not bold: one printed text (alone, or the same text in each non-empty cell), one
                # line, no items, in a row split into more grid cells than most rows on the page (ruling fragments)
                band = band or (len({c['text'] for c in nonempty}) == 1 and len(nonempty) < len(cl)
                                and '\n' not in nonempty[0]['text'] and len(nonempty[0]['text']) <= 40
                                and not any(c['items'] for c in nonempty) and len(cl) > most)
                header = (not band) and bool(nonempty) and all(c['bold'] for c in nonempty)
                sig = tuple(c['text'] for c in cl)
                repeated = header and prev_header is not None and sig == prev_header and i == 0 and pg != box['bboxes'][0][0]
                if header and not repeated and i == 0 and pg == box['bboxes'][0][0]:
                    prev_header = sig
                rows_all.append({'page': pg, 'row_on_page': i, 'cells': cl, 'header': header, 'band': band,
                                 'repeated_header': repeated, 'ncols': ncols})
        # continued row: the first data row on a continuation page with its first cell printed empty and text in
        # another cell continues the last data row of the page before (ct:continuesRow; texts are not merged)
        pages_seen = {rows_all[0]['page']} if rows_all else set()
        for r in rows_all:
            r['continues'] = False
            if r['page'] in pages_seen or r['header'] or r['repeated_header'] or r['band']:
                if r['page'] not in pages_seen and r['band']:
                    pages_seen.add(r['page'])
                continue
            pages_seen.add(r['page'])
            first = [c for c in r['cells'] if c['col'] == 0]
            first_text = first[0]['text'] if first else ''
            # also when the first cell starts mid-sentence or inside a list: lower-case word, dash/sub-bullet or roman
            # sub-item marker (a new printed row starts with a capital, a bullet or a label)
            r['continues'] = ((not first_text and any(c['text'] for c in r['cells'] if c['col'] != 0))
                              or bool(CONT_START.match(first_text)))
        n_lines = len(box['raw_lines'])
        if len(rows_all) == 1 and sum(1 for c in rows_all[0]['cells'] if c['text']) == 1 and \
                len([c for c in rows_all[0]['cells'] if c['text']][0]['text'].splitlines()) <= 1:
            rec['kind'] = 'framed text'
        elif not rows_all or sum(1 for r in rows_all for c in r['cells'] if c['text']) == 0:
            rec['kind'] = 'no text in box'
        rec['rows'] = rows_all
        rec['ncols'] = col_counts
        rec['checks'] = {
            'T1 chars in exactly one cell': (t1_total == t1_assigned, f'{t1_assigned}/{t1_total}'),
            'T2 grid consistent': (not t2_bad, str(t2_bad[:3])),
            'T3 cell text on page (pypdf)': (t3_missing == 0, f'exact {t3_exact}, words only {t3_words}, missing {t3_missing} {missing_examples}'),
            'T4 same columns on continuation pages': (len(set(col_counts)) <= 1, str(col_counts)),
        }
        out.append(rec)
    return out


def emit(pid, sha, recs, out_dir, ds=None):
    M = f'{B}sha256/{sha}'
    T = f'{M}/csp-text-v1'
    if ds is None:
        ds = Dataset()
    ds.bind('ct', CT); ds.bind('dct', DCTERMS); ds.bind('oa', OA)
    g = ds.graph(URIRef(T)); tg = ds.graph(URIRef(f'{T}/text'))

    def el(local):
        return URIRef(f'{M}/el/{local}')

    # rows by their printed start (D1, mint.py): 'p{page}-row-{hash}' over the first non-empty cell; cells and
    # columns by printed column position under the row / the box
    rows_minter = Minter()
    for rec in recs:
        bx = el(rec['box'])
        if rec['kind'] == 'framed text':
            g.add((bx, RDF.type, CT.FramedText))
            continue
        if rec['kind'] != 'table':
            g.add((bx, CT.tableProbe, Literal(rec['kind'])))
            continue
        ncols = max(rec['ncols']) if rec['ncols'] else 0
        if rec.get('borderless'):
            g.add((bx, CT.borderless, Literal(True)))
        for j in range(ncols):
            ci = el(f"{rec['box']}-c{j + 1:02d}")
            g.add((ci, RDF.type, CT.TableColumn)); g.add((ci, DCTERMS.isPartOf, bx))
            g.add((ci, CT.position, Literal(j + 1, datatype=XSD.integer)))
        band = None
        last_data = None
        for k, row in enumerate(rec['rows'], start=1):
            first = next((c['text'] for c in sorted(row['cells'], key=lambda c: c['col'])
                          if re.search(r'[A-Za-z0-9]', c['text'] or '')), '')
            rid = rows_minter.start(row['page'], 'row', first)
            ri = el(rid)
            g.add((ri, RDF.type, CT.TableRow)); g.add((ri, DCTERMS.isPartOf, bx))
            g.add((ri, CT.position, Literal(k, datatype=XSD.integer)))
            g.add((ri, CT.onPage, URIRef(f"{M}/page/{row['page']}")))
            if row['header']:
                g.add((ri, CT.isHeader, Literal(True)))
            if row['repeated_header']:
                g.add((ri, CT.isRepeatedHeader, Literal(True)))
            if row['band']:
                g.add((ri, RDF.type, CT.RowGroup))
                band = ri
            elif band is not None and not row['header']:
                g.add((ri, CT.rowGroup, band))
            if row.get('continues') and last_data is not None:
                g.add((ri, CT.continuesRow, last_data))
            if not (row['header'] or row['repeated_header'] or row['band']):
                last_data = ri
            for c in row['cells']:
                cid = el(f"{rid}-c{c['col'] + 1:02d}")
                g.add((cid, RDF.type, CT.TableCell)); g.add((cid, DCTERMS.isPartOf, ri))
                g.add((cid, CT.inColumn, el(f"{rec['box']}-c{c['col'] + 1:02d}")))
                if c['colspan'] > 1:
                    g.add((cid, CT.colSpan, Literal(c['colspan'], datatype=XSD.integer)))
                if c['rowspan'] > 1:
                    g.add((cid, CT.rowSpan, Literal(c['rowspan'], datatype=XSD.integer)))
                if not c['text']:
                    g.add((cid, CT.printedEmpty, Literal(True)))
                    continue
                tg.add((cid, CT.text, Literal(re.sub(r'\s+', ' ', c['text']).strip())))
                if rec.get('borderless') and c['bold']:  # context R4 (column group head) reads it
                    g.add((cid, CT.printedBold, Literal(True)))
                if c.get('items'):
                    if c['items']['lead']:
                        tg.add((cid, CT.leadText, Literal(c['items']['lead'])))
                    q = 0
                    for gi, grp in enumerate(c['items']['groups'], start=1):
                        container = cid
                        if grp['label'] is not None:
                            gl = el(f"{rid}-c{c['col'] + 1:02d}-g{gi:02d}")
                            g.add((gl, RDF.type, CT.CellGroup)); g.add((gl, DCTERMS.isPartOf, cid))
                            g.add((gl, CT.position, Literal(gi, datatype=XSD.integer)))
                            g.add((gl, CT.label, Literal(grp['label'])))
                            container = gl
                        for itxt in grp['items']:
                            q += 1
                            it = el(f"{rid}-c{c['col'] + 1:02d}-i{q:02d}")
                            g.add((it, RDF.type, CT.ListItem)); g.add((it, DCTERMS.isPartOf, container))
                            g.add((it, CT.position, Literal(q, datatype=XSD.integer)))
                            tg.add((it, CT.text, Literal(itxt)))
                a = URIRef(f'{cid}/anchor/1')
                tg.add((cid, CT.anchor, a)); tg.add((a, RDF.type, OA.SpecificResource)); tg.add((a, OA.hasSource, URIRef(M)))
                tg.add((a, OA.hasSelector, URIRef(f'{a}/fragment')))
                tg.add((URIRef(f'{a}/fragment'), RDF.type, OA.FragmentSelector))
                tg.add((URIRef(f'{a}/fragment'), RDF.value, Literal(f"page={row['page']}")))
                tg.add((URIRef(f'{a}/fragment'), OA.refinedBy, URIRef(f'{a}/quote')))
                tg.add((URIRef(f'{a}/quote'), RDF.type, OA.TextQuoteSelector))
                tg.add((URIRef(f'{a}/quote'), OA.exact, Literal(re.sub(r'\s+', ' ', c['text']).strip())))
    # box notes are printed under the rows: their positions follow the last row (rows and notes share the box)
    for rec in recs:
        if rec['kind'] != 'table' or not rec['rows']:
            continue
        bx = el(rec['box'])
        for ni in [n for n in g.subjects(DCTERMS.isPartOf, bx) if (n, RDF.type, CT.BoxNote) in g]:
            g.set((ni, CT.position, Literal(len(rec['rows']) + int(g.value(ni, CT.position)), datatype=XSD.integer)))
    if out_dir is None:
        return len(g), len(tg)
    for name, graph in (('tables', g), ('tables_text', tg)):
        one = Dataset(); one.bind('ct', CT); one.bind('dct', DCTERMS); one.bind('oa', OA)
        og = one.graph(graph.identifier)
        for t in graph:
            og.add(t)
        one.serialize(destination=out_dir / f'{pid}_csp_{name}.trig', format='trig')
    return len(g), len(tg)


if __name__ == '__main__':
    pdf_path, out_dir, pid = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    doc = json.loads((out_dir / f'{pid}_csp.json').read_text())
    soa_boxes = set(sys.argv[4].split(',')) if len(sys.argv) > 4 and sys.argv[4] else set()
    recs = [r for r in transcribe(pdf_path, doc) if r['box'] not in soa_boxes]
    (out_dir / f'{pid}_tables.json').write_text(json.dumps(recs, indent=1, ensure_ascii=False, default=str))
    ns, nt = emit(pid, doc['sha256'], recs, out_dir)
    print(f'{pid}: {len(recs)} boxes; graphs {ns} + {nt} triples')
    for r in recs:
        flags = ' '.join(('ok' if ok else 'FAIL') + ':' + k.split()[0] for k, (ok, d) in r['checks'].items())
        nrows = len(r['rows']); hdr = sum(1 for x in r['rows'] if x['header']); bands = sum(1 for x in r['rows'] if x['band'])
        rep = sum(1 for x in r['rows'] if x['repeated_header'])
        print(f"  {r['box']:24} {r['kind']:13} pages {r['pages']} cols {r['ncols']} rows {nrows} header {hdr} bands {bands} "
              f"rep.hdr {rep} | {flags}")
        for k, (ok, d) in r['checks'].items():
            if not ok:
                print(f'      {k}: {d[:200]}')
