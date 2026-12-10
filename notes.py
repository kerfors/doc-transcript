"""Notes graph and check C11: abbreviation entries and footnote references added to a built transcript, never changing it.

    python3 notes.py PDF BUILD_DIR PID STRUCTURE_TRIG OUT_DIR [CHECKS_JSON]

Reads the protocol PDF, the build outputs BUILD_DIR/{pid}_csp.json and {pid}_tables.json and the structure graph
(published {pid}_structure.trig or the build's {pid}_csp_structure.trig), and writes OUT_DIR/{pid}_notes.trig: one
named graph {M}/csp-text-v1/notes. Layout evidence only ("printed here, beside or under this"), no outside
vocabulary (Kerstin 2026-12-09, design v0 D1-D4):
- ct:AbbreviationEntry, one per printed entry of an abbreviation list (a section whose title has 'abbreviation',
  'glossary' or starts 'definitions of terms', outermost only) or of an 'Abbreviations:' box note. ct:abbreviation
  and ct:expansion hold the printed text; ct:printedIn names the element(s) that print it (cells, paragraphs, a box
  note); ct:inList the section or box; ct:onPage the page. IRI {M}/el/p{page}-abbr-{hash of the term} (the /el/
  scheme of mint.py). In a list section the columns are read from the PDF lines, not from the transcript (22 lists
  are transcribed one paragraph per line): an entry line has a gap of 8 pt or more whose right side starts at the
  list's expansion column (the most common start of such right sides, 4 pt); a line with no such gap that starts at
  the expansion column continues the expansion; a small line left of it continues the term (a subscript, 'C' 'max').
  Watermark letters set into a line (1.5 times its size) are left out of the text; an entry whose text has
  '(cid:' (no readable text layer) is not written.
  A note's pairs are split at ';' (else at ', X =') into 'X = y', 'X: y' or 'X, y'.
- ct:NoteReference, one per footnote mark: a raised small character (a-z, aa, 1-999, * † ‡ § ¶ #) read from the PDF
  characters (the transcript glues it to the word: 'conduct1', 'Xd'). Not marks: exponents and unit powers (a digit
  after a digit or after 'm'), degree signs printed as a raised 'o', ordinals, characters not upright, other text, Symbol and Wingdings glyphs, marks in SoA boxes (soa-tables
  owns SoA cells) and in TOC entries. ct:noteMark is the mark, ct:markIn the element that prints it (a cell when its
  box has cells), ct:noteIn the element that prints the note text: in a box, a box note of that box starting with the
  mark; else (and for marks outside boxes) a smaller-font line below the mark on the same page starting with the mark
  (outside boxes in the lower 65% of the page), not an item of a reference list. Linked only when exactly one
  element qualifies. IRI {markIn}/mark/{mark}[-n].
- ct:CitationReference, one per cited number: a raised run of digits, commas and dashes ('therapy.6', '12,13',
  '41-46') in a paragraph, item or labelled paragraph (not a table, figure, box note, TOC entry or reference list item),
  where none of its marks is linked as a footnote above. A range of 30 or less is expanded; ct:citationText keeps the
  run as printed. ct:cites is the item of a reference list (doco:BibliographicReferenceList) whose printed number (its
  marker, or a number at the start of its first line) is that number; when several lists have it, the nearest list
  starting on or after the citing page, else the nearest before. Linked only when exactly one item qualifies.
  IRI {citedIn}/cite/{n}[-k]. Author-year citations and bracketed numbers are not read (Kerstin 2026-12-09).
C11 fails when an end of a link is not an element of the structure graph, when a cited element is not an item of a
reference list, when an entry IRI repeats, or when a
PDF line this step reads differs from the transcript's line text (the build does not match the PDF reading).
Unresolved and ambiguous marks and unparsed list lines are counted in the detail (findings, not links).
With CHECKS_JSON ('-' for none), 'C11 notes links resolve' is added to it.
"""
import collections
import hashlib
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

import pdfplumber
from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

from csp_transcribe import extract as X
from csp_transcribe.mint import Minter

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
DOCO = Namespace('http://purl.org/spar/doco/')
ABBR_TITLE = re.compile(r'abbreviation|glossary|^definitions? of terms', re.I)
HEADER_LINE = re.compile(r'(?i)^(terms?|abbreviations?)(\s*/\s*(terms?|abbreviations?))?\s+'
                         r'(definitions?|meanings?|descriptions?|explanations?|full terms?)$')
NOTE_ABBR = re.compile(r'(?i)^abbreviations?(\s+and\s+definitions?)?\s*[:.]\s*')
SYM = '*†‡§¶#'
NUMRUN = re.compile(r'^\d{1,3}(?:[-\u2013,]\d{1,3})*$')
REF_NUMBER = re.compile(r'^\[?(\d{1,3})[.\])]?$')
REF_LEAD = re.compile(r'^\[?(\d{1,3})[.\])]?(?:\s+\S|$)')
MARK = re.compile(r'^(?:[a-z]|([a-z])\1|\d{1,3}|[' + SYM + r']{1,3})$')
NOT_MARK_FAMILIES = X.SYMBOL_FAMILIES | {'Wingdings', 'Wingdings2', 'Wingdings3', 'ZapfDingbats'}
GAP = 8
COL_TOL = 4


def raw_lines(p, i):
    """The page's lines as extract.read_pages forms them (same tolerances), with their characters; lid '{page}:{k}'."""
    X.printed_chars(p)
    tol = {'x_tolerance': X.X_TOL}
    raw = [l for l in p.extract_text_lines(return_chars=True, **tol) if l['text'].strip()]
    words = [w for l in raw for w in l['text'].split() if w.isalpha()]
    if len(words) >= 20 and sum(1 for w in words if len(w) == 1) > 0.35 * len(words):
        area = p.width * p.height
        raster = any((im['x1'] - im['x0']) * (im['bottom'] - im['top']) >= X.MAX_IMAGE_SHARE * area for im in p.images)
        tol = {'x_tolerance_ratio': X.X_TOL_RATIO_OCR} if raster else {'x_tolerance': X.X_TOL_SPACED}
        raw = [l for l in p.extract_text_lines(return_chars=True, **tol) if l['text'].strip()]
    return {f'{i}:{k}': l for k, l in enumerate(raw)}


def raised(line):
    """Raised small character runs in a line: (text, first char, char before)."""
    cs = [c for c in line['chars'] if c['text'].strip()]
    if len(cs) < 2:
        return []
    size = collections.Counter(round(c['size'], 1) for c in cs).most_common(1)[0][0]
    base = statistics.median(c['bottom'] for c in cs if round(c['size'], 1) == size)
    runs, cur = [], []
    for c in line['chars']:
        small = (c['text'].strip() and c['upright'] and c['size'] <= 0.8 * size
                 and c['bottom'] < base - 0.15 * size)
        if small or (cur and c['text'] == ',' and c['size'] <= 0.8 * size):
            cur.append(c)
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    out = []
    for g in runs:
        t = ''.join(c['text'] for c in g).strip(' ,')
        if t:
            k = line['chars'].index(g[0])
            j = line['chars'].index(g[-1]) + 1
            if t == 'o' and k and line['chars'][k - 1]['text'].isdigit() and j < len(line['chars']) and \
                    line['chars'][j]['text'] in 'CF':
                continue   # a degree sign printed as a raised 'o' (38oC)
            out.append((t, g[0], line['chars'][k - 1]['text'] if k else ''))
    return out


def marks(t, first, prev):
    """The footnote marks in a raised run, [] when it is not a mark run."""
    if X.family(first['fontname']) in NOT_MARK_FAMILIES:
        return []
    ms = [x.strip() for x in t.split(',') if x.strip()]
    if not ms or not all(MARK.match(x) for x in ms):
        return []
    if ms[0].isdigit() and prev and (prev.isdigit() or prev in 'mM'):
        return []
    return ms


def oversize(l):
    """Characters 1.5 times the line's common size or more: a watermark letter set into the line."""
    size = collections.Counter(round(c['size'], 1) for c in l['chars'] if c['text'].strip()).most_common(1)[0][0]
    return {id(c) for c in l['chars'] if c['size'] >= 1.5 * size}


def chars_text(cs):
    out = ''
    for a, b in zip([None] + cs, cs):
        if a is not None and b['x0'] - a['x1'] > X.X_TOL:
            out += ' '
        out += b['text']
    return re.sub(r'\s+', ' ', out).strip()


def split_text(l, k):
    """The line's text before and from character k (the line text keeps the spaces the characters do not);
    rebuilt from the characters without watermark letters when the line has some."""
    big = oversize(l)
    if big:
        cs = [c for c in l['chars'] if c['text'].strip() and id(c) not in big]
        kk = sum(1 for c in l['chars'][:k] if c['text'].strip() and id(c) not in big)
        return chars_text(cs[:kk]), chars_text(cs[kk:])
    n = sum(1 for c in l['chars'][:k] if c['text'].strip())
    t = l['text']
    i = 0
    while n:
        if t[i].strip():
            n -= 1
        i += 1
    return t[:i].strip(), t[i:].strip()


def starts_with_mark(text, mk):
    return re.match(re.escape(mk) + r'(?=[\s.):]|[A-Z(\[])', text) is not None


def cited_numbers(t):
    """The numbers of a citation run: '12,13' -> [12, 13], '41-46' -> 41..46 (a range over 30 gives its two ends)."""
    out = []
    for part in t.split(','):
        m = re.match(r'^(\d+)[-\u2013](\d+)$', part)
        if m:
            a, b = int(m[1]), int(m[2])
            out += list(range(a, b + 1)) if 0 < b - a <= 30 else [a, b]
        elif part:
            out.append(int(part))
    return out


def walk(n, out):
    if isinstance(n, dict):
        if n.get('id') and 'line_ids' in n:
            out.append(n)
        for v in n.values():
            if isinstance(v, (list, dict)):
                walk(v, out)
    elif isinstance(n, list):
        for v in n:
            walk(v, out)


def cell_iris(recs):
    """(page, bbox, cell local id) of every table cell, ids as tables.emit mints them."""
    rows_minter = Minter()
    out = collections.defaultdict(list)
    for rec in recs:
        if rec['kind'] != 'table':
            continue
        for row in rec['rows']:
            first = next((c['text'] for c in sorted(row['cells'], key=lambda c: c['col'])
                          if re.search(r'[A-Za-z0-9]', c['text'] or '')), '')
            rid = rows_minter.start(row['page'], 'row', first)
            for c in row['cells']:
                out[rec['box']].append((row['page'], c['bbox'], f"{rid}-c{c['col'] + 1:02d}"))
    return out


def cell_at(cells, box, page, ch):
    x, y = (ch['x0'] + ch['x1']) / 2, (ch['top'] + ch['bottom']) / 2
    hit = [cid for p, (x0, t, x1, b), cid in cells.get(box, []) if p == page and x0 - 1 <= x <= x1 + 1 and t - 1 <= y <= b + 1]
    return hit[0] if len(hit) == 1 else None


def main():
    pdf_p, build, pid, structure_p, out_dir = (Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]),
                                               Path(sys.argv[5]))
    checks_p = Path(sys.argv[6]) if len(sys.argv) > 6 and sys.argv[6] != '-' else None
    here = Path(__file__).resolve().parent
    if subprocess.check_output(['git', '-C', str(here), 'status', '--porcelain', '--untracked-files=no'],
                               text=True).strip():
        raise SystemExit('doc-transcript has uncommitted changes; commit first so ct:producerCommit names this code')
    commit = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()

    doc = json.loads((build / f'{pid}_csp.json').read_text())
    recs = json.loads((build / f'{pid}_tables.json').read_text())
    src = Dataset()
    src.parse(structure_p, format='trig')
    graphs = [g for g in src.graphs() if len(g)]
    if len(graphs) != 1:
        raise ValueError(f'{structure_p}: expected one structure graph, got {[str(g.identifier) for g in graphs]}')
    sg = graphs[0]
    T = str(sg.identifier)
    if (URIRef(T), RDF.type, CT.Transcription) not in sg:
        raise ValueError(f'{structure_p}: graph {T} is not a ct:Transcription')
    M = T.rsplit('/', 1)[0]
    if M.rsplit('/', 1)[1] != doc['sha256']:
        raise ValueError(f'{structure_p} is not the transcription of {build / f"{pid}_csp.json"}')
    base = M + '/el/'
    elements = {s for s in sg.subjects(RDF.type, None) if str(s).startswith(base)}

    def el(local):
        return URIRef(base + local)

    nodes = []
    for part in ('front', 'body', 'appended'):
        walk(doc.get(part), nodes)
    by_id = {n['id']: n for n in nodes}
    tabled = {r['box'] for r in recs if r['kind'] == 'table'}
    soa_boxes = {str(b)[len(base):] for b in sg.subjects(CT.transcriptStatus, CT['TranscriptStatus-soa_tables'])}
    cells = cell_iris(recs)
    refs_items = set()
    for n in nodes:
        if n.get('kind') == 'list' and n.get('reference_list'):
            refs_items |= {it['id'] for it in n['items']}
    lists = []

    def collect_lists(n):
        if isinstance(n, dict):
            if n.get('kind') == 'list':
                lists.append(n)
            for v in n.values():
                if isinstance(v, (list, dict)):
                    collect_lists(v)
        elif isinstance(n, list):
            for v in n:
                collect_lists(v)

    for part in ('front', 'body', 'appended'):
        collect_lists(doc.get(part))
    ref_lists = []   # (first page, {printed number: [item ids]}) of each reference list
    ref_list_item_ids = set()
    for n in lists:
        if n.get('reference_list'):
            ref_list_item_ids |= {it['id'] for it in n['items']}
            numbered = collections.defaultdict(list)
            for it in n['items']:
                if it['kind'] != 'item':
                    continue
                mm = REF_NUMBER.match(it['marker'].strip()) if it.get('marker') else REF_LEAD.match(it['lines'][0])
                if mm:
                    numbered[int(mm[1])].append(it['id'])
            ref_lists.append((n['first_page'], numbered))

    def cited_item(num, page):
        hits = [(fp, its[num]) for fp, its in ref_lists if num in its]
        after = sorted((h for h in hits if h[0] >= page), key=lambda h: h[0])
        before = sorted((h for h in hits if h[0] < page), key=lambda h: -h[0])
        pick = (after or before or [(None, [])])[0][1]
        return pick[0] if len(pick) == 1 else None
    lid_el, lid_note = {}, {}
    for n in nodes:
        for l in n.get('line_ids') or []:
            lid_el.setdefault(l, n['id'])
        for gi, grp in enumerate(n.get('note_groups') or []):
            for l in grp:
                lid_note[l] = (n['note_ids'][gi], n['id'])
    notes_of = collections.defaultdict(list)
    for n in nodes:
        for gi, txt in enumerate(n.get('notes') or []):
            notes_of[n['id']].append((n['note_ids'][gi], txt, (n.get('note_pages') or [None] * (gi + 1))[gi]))

    ds = Dataset()
    for prefix, ns in (('ct', CT), ('prov', PROV), ('dct', DCTERMS)):
        ds.bind(prefix, ns)
    N = URIRef(f'{T}/notes')
    g = ds.graph(N)
    minter = Minter()
    mismatched = []
    stats = collections.Counter()
    entry_ends = []

    def add_entry(page, term, expansion, printed_in, in_list, form):
        term, expansion = re.sub(r'\s+', ' ', term).strip(), re.sub(r'\s+', ' ', expansion).strip(' ;')
        if not term or not expansion or len(term) > 40 or len(term.split()) > 5 or '(cid:' in term + expansion:
            stats['unparsed_list' if form == 'list' else 'unparsed_note_pair'] += 1
            return
        e = el(minter.start(page, 'abbr', term))
        g.add((e, RDF.type, CT.AbbreviationEntry))
        g.add((e, CT.abbreviation, Literal(term)))
        g.add((e, CT.expansion, Literal(expansion)))
        g.add((e, CT.inList, el(in_list)))
        g.add((e, CT.onPage, URIRef(f'{M}/page/{page}')))
        for p in dict.fromkeys(printed_in):
            g.add((e, CT.printedIn, el(p)))
            entry_ends.append(p)
        entry_ends.append(in_list)
        stats[f'entries_{form}'] += 1

    with pdfplumber.open(pdf_p) as pdf:
        page_lines = {}

        def lines_of(i):
            if i not in page_lines:
                page_lines[i] = raw_lines(pdf.pages[i - 1], i)
                for lid, l in page_lines[i].items():
                    want = doc['line_text'].get(lid)
                    if want is not None and want != l['text']:
                        mismatched.append(lid)
            return page_lines[i]

        def el_of(lid, ch):
            """Element printing character ch of line lid: box note, cell (by position) or the line's element."""
            if lid in lid_note:
                return lid_note[lid][0], lid_note[lid][1]
            e = lid_el.get(lid)
            if e is None:
                return None, None
            n = by_id[e]
            if n.get('kind') == 'table':
                c = cell_at(cells, e, int(lid.split(':')[0]), ch) if e in tabled else None
                return (c or e), e
            return e, None

        # abbreviation list sections (outermost)
        def sections(n, inside):
            if isinstance(n, dict):
                hit = n.get('kind') in ('section', 'subsection') and ABBR_TITLE.search(n.get('title') or '')
                if hit and not inside:
                    yield n
                for v in n.values():
                    if isinstance(v, (list, dict)):
                        yield from sections(v, inside or bool(hit))
            elif isinstance(n, list):
                for v in n:
                    yield from sections(v, inside)

        for part in ('front', 'body', 'appended'):
            for sec in sections(doc.get(part), False):
                stats['lists'] += 1
                sub = []
                walk(sec.get('children'), sub)
                lids = [l for n in sub for l in (n.get('line_ids') or [])]
                lids += [l for n in sub for grp in (n.get('note_groups') or []) for l in grp]
                lids = sorted(dict.fromkeys(lids), key=lambda x: tuple(map(int, x.split(':'))))
                ls = []
                for lid in lids:
                    l = lines_of(int(lid.split(':')[0])).get(lid)
                    if l is not None:
                        ls.append((lid, l))

                def gap_split(l):
                    cs = l['chars']
                    for k in range(1, len(cs)):
                        if cs[k]['x0'] - cs[k - 1]['x1'] >= GAP and cs[k - 1]['text'].strip() and cs[k]['text'].strip():
                            yield k

                rights = collections.Counter(round(l['chars'][k]['x0']) for _, l in ls for k in gap_split(l))
                if not rights:
                    stats['unparsed_list_lines'] += len(ls)
                    continue
                col = rights.most_common(1)[0][0]
                cur = None

                def flush():
                    if cur is not None:
                        add_entry(cur['page'], cur['term'], X.join_lines(cur['exp']), cur['in'], sec['id'], 'list')

                for lid, l in ls:
                    if HEADER_LINE.match(l['text'].strip()):
                        continue
                    cs = l['chars']
                    k = next((k for k in gap_split(l) if abs(cs[k]['x0'] - col) <= COL_TOL), None)
                    if k is not None:
                        flush()
                        term, exp = split_text(l, k)
                        a = el_of(lid, next(c for c in cs if c['text'].strip()))[0]
                        b = el_of(lid, cs[k])[0]
                        cur = {'page': int(lid.split(':')[0]), 'term': term, 'exp': [exp], 'in': [x for x in (a, b) if x]}
                    elif cur is not None and abs(l['x0'] - col) <= COL_TOL:
                        cur['exp'].append(split_text(l, 0)[1])
                        b = el_of(lid, next(c for c in cs if c['text'].strip()))[0]
                        if b:
                            cur['in'].append(b)
                    elif (cur is not None and l['x0'] < col - COL_TOL and len(l['text'].strip()) <= 4
                          and int(lid.split(':')[0]) == cur['page']):
                        cur['term'] += l['text'].strip()
                    else:
                        stats['unparsed_list_lines'] += 1
                flush()

        # abbreviation box notes
        for box, ns in notes_of.items():
            for nid, txt, page in ns:
                m = NOTE_ABBR.match(txt)
                if not m:
                    continue
                stats['abbr_notes'] += 1
                body = txt[m.end():].strip().rstrip('.')
                if ';' in body:
                    pieces = body.split(';')
                elif '=' in body:
                    pieces = re.split(r',\s+(?=[^\s,=][^,=]{0,30}?\s*=)', body)
                else:
                    pieces = [body]
                for pc in pieces:
                    pc = pc.strip()
                    if '=' in pc:
                        t, e = pc.split('=', 1)
                    elif ':' in pc:
                        t, e = pc.split(':', 1)
                    else:
                        mm = re.match(r'^(\S*[A-Z0-9]\S*),\s+(.+)$', pc)
                        if not mm:
                            stats['unparsed_note'] += 1
                            continue
                        t, e = mm.groups()
                    add_entry(page or int(by_id[box].get('first_page') or by_id[box].get('page')), t, e,
                              [nid], box, 'note')

        # footnote marks
        refs = 0
        unresolved, ambiguous = collections.Counter(), collections.Counter()
        seen_mark = collections.Counter()
        seen_cite = collections.Counter()
        body_size = collections.Counter(round(c['size'], 1) for i in range(1, len(pdf.pages) + 1)
                                        for l in lines_of(i).values() for c in l['chars']
                                        if c['text'].strip()).most_common(1)[0][0]
        for i in range(1, len(pdf.pages) + 1):
            L = lines_of(i)
            h = pdf.pages[i - 1].height
            foot = []   # (mark, top, element) of lines smaller than the document's body size that start with a mark
            for lid, l in L.items():
                cs = [c for c in l['chars'] if c['text'].strip()]
                if statistics.median(c['size'] for c in cs) > body_size - 0.4:
                    continue
                e, _ = el_of(lid, cs[0])
                if e is None or e in refs_items:
                    continue
                rs = raised(l)
                if rs and rs[0][1] is cs[0]:
                    ms = marks(*rs[0])
                    lead = ms[0] if len(ms) == 1 else None
                else:
                    mm = re.match(r'^([a-z]|\d{1,3}|[' + SYM + r']{1,3})[\s.)]\s*\S', l['text'])
                    lead = mm.group(1) if mm else None
                if lead:
                    foot.append((lead, l['top'], e))
            for lid, l in L.items():
                for t, first, prev in raised(l):
                    if first is next(c for c in l['chars'] if c['text'].strip()):
                        continue
                    ms = marks(t, first, prev)
                    run = t.replace(' ', '')
                    cite = (NUMRUN.match(run) and not (prev and (prev.isdigit() or prev in 'mM'))
                            and lid not in lid_note and lid_el.get(lid) not in ref_list_item_ids
                            and by_id.get(lid_el.get(lid), {}).get('kind') not in (None, 'table', 'figure', 'toc_entry'))
                    if not ms and not cite:
                        continue
                    e, box = el_of(lid, first)
                    if e is None:
                        continue
                    if box is None and lid in lid_note:
                        box = lid_note[lid][1]
                    if box in soa_boxes or by_id.get(lid_el.get(lid), {}).get('kind') == 'toc_entry':
                        continue
                    linked = 0
                    for mk in ms:
                        targets = set()
                        if box is not None:
                            targets = {nid for nid, txt, _ in notes_of.get(box, []) if starts_with_mark(txt, mk)}
                        if not targets:
                            low = 0 if box is not None else 0.35 * h
                            targets = {fe for fm, ft, fe in foot if fm == mk and ft > l['top'] and ft >= low and fe != e}
                        if len(targets) != 1:
                            (ambiguous if targets else unresolved)['box' if box is not None else 'body'] += 1
                            continue
                        tgt = targets.pop()
                        seen_mark[(e, mk)] += 1
                        n = seen_mark[(e, mk)]
                        r = URIRef(f'{base}{e}/mark/{mk}' + (f'-{n}' if n > 1 else ''))
                        g.add((r, RDF.type, CT.NoteReference))
                        g.add((r, CT.noteMark, Literal(mk)))
                        g.add((r, CT.markIn, el(e)))
                        g.add((r, CT.noteIn, el(tgt)))
                        g.add((r, CT.onPage, URIRef(f'{M}/page/{i}')))
                        refs += 1
                        linked += 1
                        stats['refs_box' if box is not None else 'refs_body'] += 1
                    if not cite or linked:
                        continue
                    for num in cited_numbers(run):
                        item = cited_item(num, i)
                        if item is None:
                            stats['cites_unresolved'] += 1
                            continue
                        seen_cite[(e, num)] += 1
                        k = seen_cite[(e, num)]
                        r = URIRef(f'{base}{e}/cite/{num}' + (f'-{k}' if k > 1 else ''))
                        g.add((r, RDF.type, CT.CitationReference))
                        g.add((r, CT.citationNumber, Literal(num, datatype=XSD.integer)))
                        g.add((r, CT.citationText, Literal(run)))
                        g.add((r, CT.citedIn, el(e)))
                        g.add((r, CT.cites, el(item)))
                        g.add((r, CT.onPage, URIRef(f'{M}/page/{i}')))
                        stats['cites'] += 1

    ends = set(entry_ends) | {str(o)[len(base):] for o in g.objects(None, CT.markIn)} | \
        {str(o)[len(base):] for o in g.objects(None, CT.noteIn)} | \
        {str(o)[len(base):] for o in g.objects(None, CT.citedIn)} | {str(o)[len(base):] for o in g.objects(None, CT.cites)}
    unresolved_ends = sorted(x for x in ends if el(x) not in elements)
    ref_list_items = {s for lst in sg.subjects(RDF.type, DOCO.BibliographicReferenceList)
                      for s in sg.subjects(DCTERMS.isPartOf, lst)}
    not_ref_items = sorted(str(o)[len(base):] for o in set(g.objects(None, CT.cites)) if o not in ref_list_items)
    ok = not unresolved_ends and not mismatched and not not_ref_items

    run = URIRef(f'{N}/run')
    g.add((N, RDF.type, CT.NotesGraph))
    g.add((N, RDF.type, PROV.Entity))
    g.add((N, PROV.wasDerivedFrom, URIRef(T)))
    g.add((N, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, CT.producerCommit, Literal(commit)))
    for name, p in (('structure', structure_p), ('pdf', pdf_p)):
        inp = URIRef(f'{N}/input/{name}')
        g.add((run, PROV.used, inp))
        g.add((inp, CT.sha256, Literal(hashlib.sha256(p.read_bytes()).hexdigest())))

    out_dir.mkdir(parents=True, exist_ok=True)
    ds.serialize(destination=out_dir / f'{pid}_notes.trig', format='trig')
    detail = (f"abbreviation entries {stats['entries_list']} from {stats['lists']} lists "
              f"(unparsed lines {stats['unparsed_list_lines']}, {stats['unparsed_list']} rejected) and "
              f"{stats['entries_note']} from {stats['abbr_notes']} notes (unparsed pieces {stats['unparsed_note']}, rejected {stats['unparsed_note_pair']}); "
              f"note references {stats['refs_box']} in boxes, {stats['refs_body']} in body text; "
              f"marks unresolved box {unresolved['box']} body {unresolved['body']}, "
              f"ambiguous box {ambiguous['box']} body {ambiguous['body']}; "
              f"citation references {stats['cites']} (cited numbers unresolved {stats['cites_unresolved']}); "
              f"cited elements not reference list items {not_ref_items[:5]}; "
              f"unresolved ends {unresolved_ends[:5]}; line text mismatches {mismatched[:5]}")
    if checks_p is not None:
        checks = json.loads(checks_p.read_text())
        checks['results']['C11 notes links resolve'] = {'pass': ok, 'detail': detail}
        checks_p.write_text(json.dumps(checks, indent=1, ensure_ascii=False))
    print(pid, 'C11', 'pass' if ok else 'FAIL', detail)
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
