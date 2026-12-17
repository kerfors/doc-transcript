"""Extract the printed structure of a protocol PDF from its text layer.

Transcript, not interpretation: blocks as printed, with physical pages. No model involved.
Output is a JSON document of record (a tree of blocks); identity is minted later (mint.py).

Rules (layout heuristics, each recorded in the output so a reviewer can see why a block is what it is):
- Running header: lines with top < 50. Footer: last line of a page, digits only, near the bottom -> printed page label.
- Running header/footer pattern (top/bottom 12% of the page, digits masked): repeats on 40% of all pages, or on 10+
  pages and 80% of the pages from its first to its last page (documents that join several protocol versions, each
  with its own header or footer). A line just outside the zone, within 15 pt of a header/footer line, is part of the
  header/footer when its pattern sits there on 40% of all pages. The first or last line of a page, outside the zone
  but in the top/bottom 20%, is header/footer when its pattern is a header/footer pattern and sits there on 10+ pages
  (a protocol version in a joined document that prints its header lower on the page).
- A dot-leader TOC entry in the front matter, with no TOC section open, ends the open front-matter section (a TOC
  whose title line is merged with its first entry).
- Page 1 without a printed page label and in another font family than the body is a cover page added by the registry.
- Numbered heading: whole line bold, matches '^\\d+(\\.\\d+)*\\.\\s'. Level = number of label parts.
  On a letter-spaced page covered by one image (OCR text layer, no bold) a numbered line whose label and title
  match a TOC entry.
- Unnumbered heading: whole line bold, not in a table, and (ends with ':' or (no ':' , <= 8 words, no final '.')),
  and not a connector line (only 'or', 'and', 'and/or' or 'nor', any case, optional ':').
  First content line of a page in the front matter and size >= 12 -> top-level section of the front matter;
  otherwise a sub-heading inside the current section. In the body, a sub-heading in smaller type (more than 0.4 pt)
  directly under a sub-heading set in its section's heading size (within 0.2 pt; a heading whose number is not in the
  text layer) is a sub-heading of that one, as are the next ones in that smaller type.
- Table box: a ruled table found by pdfplumber; continued on the next page when the next page's first content is a
  table, or is a scanned page (one picture >= 80% of the page) whose text layer is in another family than the body
  (its OCR layer). Lines in smaller type directly under a table are its notes. A note line continues the note before
  (wrapped line) on the same page within 1.6 x the line pitch, unless it starts a new note (a label such as
  'Abbreviations:' or 'Note:', a footnote sign, or a footnote letter or number followed by a capital), when it starts
  in lower case, when the line before ends with ';' or ',' (a wrapped abbreviation list), or when the line before
  runs to the right edge of the table (of the text area for a figure) and does not end with '.'.
- Borderless table box: a table printed with horizontal rules only, found between a top and a bottom rule by
  borderless.py (conditions there); a box like a ruled table box (continuation, caption, notes), marked borderless.
- Redaction: a one-column ruled box whose text is empty or 'CCI', not inside a larger table; or a line whose text is
  only 'CCI' in a non-body size.
- Figure box: on a page with images, lines in a font family other than the body family, except numbered headings.
  Also, on a page with content lines and no such figure: embedded images that touch are joined into one picture
  (tiles); each picture covering >= 10% and < 80% of the page and not overlapping a ruled table becomes a figure box
  without lines (a picture whose labels are inside the image). >= 80% with text on the page is a background.
- Image page: a page with images and no content line once running header and footer are removed.
- List item: line starting with a printed marker ('[1000]', bullet in Symbol font (a bullet-like sign, a minus or an
  unmapped private-use code; not '≥', '<' or a Greek letter), 'a.' / '1)' / 'A.'; a labelled sub-criterion '[1a]',
  '8a.', '8a)', when the last list in the section has an item numbered 8 or 7 in the same form; a bracketed letter or
  roman numeral '[A]', '[a]', '[ii]'; a criterion label 'I 01.' / 'E 01.'), or an entry with a
  hanging indent in a section titled 'References'. Consecutive items form one list. A line in body weight (not bold)
  starting with the next decimal label one level below the current numbered section (4.1.1, then 4.1.2, ... in 4.1)
  is a list item with that label as marker. A line indented further than the item's first line, within 1.6 x the
  line pitch, after a line that runs to the right margin and does not end with '.', continues the item (wrapped
  line), unless it starts with a bullet-like sign or a capital letter. A roman numeral of two or more letters
  ('ii)', '(iii)', 'iv.') is a marker when the open list has an item with the numeral before it in the same form
  ('i)' before 'ii)', 'iii)' before 'iv)'); otherwise the line is text. A capital letter marker other than 'A.'
  needs an item with a capital letter marker of the same style in the last list of the section.
- Item paragraph: an unmarked line that would start a new paragraph while a list is open, printed further right
  than the marker line of an open item (more than 3 pt), is a paragraph inside the deepest such item (a note or
  explanatory text printed under a criterion). The list stays open, so the next item continues it. Not in References.
- Connector line ('or', 'AND', 'and/or', 'nor'), bold or after a vertical gap, while a list is open: a paragraph of
  its own between the alternatives it joins, that is inside the parent of the item it follows at its own indent
  (among that parent's sub-items in reading order); after a top-level item, inside that item. The list stays open;
  the next line does not join the connector paragraph. In body weight without a gap it continues the line before
  (a wrapped last word).
- Paragraph: consecutive body lines; a new paragraph starts at a vertical gap > 1.3 x the line pitch. The first line
  of a page continues the open block of the page before when that block ends near the page foot and either its last
  line runs to the right margin, or the new line starts in lower case (not a bullet-like sign) at the indent of that
  last line and the last line does not end with '.'.
- Table of contents: lines of the section titled 'Table of Contents' parsed as label, title, printed page.
- Box caption: a bold 'Table N ...' / 'Figure N ...' line directly before a box; also a bold label alone on its line
  ('Table 5-0') with the bold title lines directly under it on the same page (up to 3; a caption printed on 2-4 lines).
- Printed characters (printed_chars, before lines are formed; tables.py uses the same): a character in a Symbol font
  that the text layer gives as a private-use code U+F0xx is the Symbol-encoding character xx in Unicode (U+F0B3 -> ≥,
  U+F06D -> μ), unless that table gives a private-use code too; '<' or '>' with a hairline rule of its own width at
  its foot is '≤' or '≥'; a line of smaller type (<= 0.9 x the median size of a line, same font family) whose top lies
  inside that line, below its top, whose foot is at most half a size below that line's foot and which lies within its
  width, starting where a character of that line ends (within 1.5 pt), is a subscript of that line and is placed on
  it ('H2 blockers', not 'H blockers ... 2').
"""
import collections
import json
import re
import statistics
import sys
from pathlib import Path

import pdfplumber
from pypdf._codecs.symbol import _symbol_encoding

from csp_transcribe import borderless

X_TOL = 1.5
X_TOL_SPACED = 3.0  # pages whose text layer is letter-spaced (most alphabetic tokens one letter long)
X_TOL_RATIO_OCR = 0.35  # the same on a page covered by one image (an OCR text layer over a raster page): tolerance
# as a share of the character size; invisible OCR fonts (CALS_InvisibleTTFont) need about 4 pt at 12 pt
HEADER_MAX_TOP = 50
NUM_HEADING = re.compile(r'^(\d+(?:\.\d+)*)\.?\s+(\D.*)$')
CAPTION = re.compile(r'^(Table|Figure)\s+[A-Za-z]{0,3}\d[0-9A-Za-z.\u2013-]*[:.]?\s+\S')
CAPTION_LABEL = re.compile(r'^(Table|Figure)\s+[A-Za-z]{0,3}\d[0-9A-Za-z.\u2013-]*[:.]?$')  # label alone on its line
LABEL = re.compile(r'[A-Z][A-Za-z ()/]{1,60}')
TOC_DOTS = re.compile(r'\.{5,}\s*\d+\s*$')
TOC_TITLES = {'table of contents', 'contents'}
PAGE_OF = re.compile(r'Page:?\s*(\d+)\s*of\s*\d+', re.I)
HEADER_ZONE = 0.12
REPEAT_SHARE = 0.4
RUN_MIN_PAGES = 10
RUN_SHARE = 0.8
EDGE_GAP = 15
SHIFT_ZONE = 0.2
TOC_ENTRY = re.compile(r'^(?:(\d+(?:\.\d+)*)\.?\s+)?(.+?)\s*\.{3,}\s*(\d+)$')
MARKER = re.compile(r'^(\[(?:\d+|\d{1,2}[a-z]|[A-Za-z]|[ivx]+)\]|\(?[a-z]\)|[a-z]\.|[A-Z]\.|\d{1,2}[a-z]\)|\d+\)|\d{1,2}[a-z]\.|\d+\.|[IE] ?\d{2}\.)\s+(.*)$')
ROMAN_MARKER = re.compile(r'^(\(?(x{0,3}(?:ix|iv|v?i{0,3}))\)|(x{0,3}(?:ix|iv|v?i{0,3}))\.)\s+(.*)$')
ROMAN = ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv', 'xvi', 'xvii',
         'xviii', 'xix', 'xx']
NUM_ITEM = re.compile(r'^(\d+(?:\.\d+)+)\s+(\D.*)$')
CONNECTOR = re.compile(r'^(?:or|and|and/or|nor)\s*:?$', re.I)
REFS_TITLE = re.compile(r'^(?:list of )?references?(?: list)?$', re.I)   # 'References', 'REFERENCE', 'List of References', 'Reference list'
LETTERED = re.compile(r'(\[?)(\d+)[a-z]([.)\]])')  # as in mint.nest_items
BULLETISH = re.compile(r'^(?:[^\w\s(\[\u201c"\']|o)\s')
REDACTION_LABELS = {'CCI', 'PPD'}
MIN_IMAGE_SHARE = 0.10
MAX_IMAGE_SHARE = 0.80
TILE_GAP = 2.0
BULLET_CHARS = {'', '•', '', '▪', '–'}
SYMBOL_FAMILIES = {'Symbol', 'SymbolMT'}
SYMBOL_PUA = {0xF000 + i: ch for i, ch in enumerate(_symbol_encoding)
              if ch and not '\ue000' <= ch <= '\uf8ff' and i >= 0x20}
SUBSCRIPT_SIZE = 0.9
# sub-heading nesting: same size as the section heading (pt), smaller than the sub-heading above it (pt)
SAME_SIZE = 0.2
SMALLER_SIZE = 0.4


def family(fontname: str) -> str:
    name = fontname.split('+')[-1]
    return re.split(r'[,\-]', name)[0].rstrip('0123456789')


def is_bold(fontname: str) -> bool:
    return 'Bold' in fontname


def marker_style(marker: str):
    """Style key and value of a '1.', '1)', 'a.', 'a)', '(a)' or 'A.' marker; None for other markers."""
    m = re.fullmatch(r'(\()?(\d+|[a-z]|[A-Z])([.)])', marker or '')
    if m is None:
        return None
    v = m.group(2)
    return ('1' if v.isdigit() else 'a' if v.islower() else 'A', m.group(1) or '', m.group(3)), (int(v) if v.isdigit() else ord(v))


def roman_marker(text: str, lst):
    """Marker and rest of a line starting with a roman numeral of two or more letters ('ii)', '(iii)', 'iv.') when the
    open list has an item with the numeral before it in the same form; else None."""
    m = ROMAN_MARKER.match(text)
    if m is None or lst is None:
        return None
    num = m.group(2) or m.group(3)
    if len(num) < 2 or num not in ROMAN:
        return None
    prev = m.group(1).replace(num, ROMAN[ROMAN.index(num) - 1], 1)
    if any(it['marker'] == prev for it in lst['items']):
        return m.group(1), m.group(4)
    return None


def marker_in_context(marker: str, lst) -> bool:
    """False for a labelled sub-criterion ('8a.', '8a)', '[16b]') unless the list has an item numbered N or N - 1 in
    the same form ('8.', '7.', '[15]', '[15a]'), and for a capital letter marker ('B.') that can neither start nor
    continue a sequence (marker_can_open)."""
    m = re.fullmatch(r'(\[?)(\d+)[a-z]([.)\]])', marker)
    if m:
        form = re.compile(re.escape(m.group(1)) + r'(\d+)[a-z]?' + re.escape(m.group(3)))
        nums = {int(f.group(1)) for f in (form.fullmatch(it['marker'] or '') for it in (lst['items'] if lst else []))
                if f}
        return int(m.group(2)) in nums or int(m.group(2)) - 1 in nums
    if re.fullmatch(r'[A-Z][.)]', marker):
        return marker_can_open(marker, lst)
    return True


def marker_can_open(marker: str, lst) -> bool:
    """False for a '1.', '1)', 'a.', 'a)', '(a)' or 'A.' marker that can neither start a sequence (1, a, i or A)
    nor continue one: the open list has no item with a marker of the same style."""
    ms = marker_style(marker)
    if ms is None or ms[1] in (1, ord('a'), ord('i'), ord('A')):
        return True
    return any((marker_style(it['marker']) or (None,))[0] == ms[0] for it in (lst['items'] if lst is not None else []))


def printed_chars(page) -> None:
    """Correct the page's characters in place, once, before any lines are formed (see 'Printed characters')."""
    if getattr(page, 'printed_chars_done', False):
        return
    rules = [r for r in page.rects if r['height'] < 1]
    for c in page.chars:
        if family(c['fontname']) in SYMBOL_FAMILIES and len(c['text']) == 1 and ord(c['text']) in SYMBOL_PUA:
            c['text'] = SYMBOL_PUA[ord(c['text'])]
        elif c['text'] in ('<', '>') and any(abs(r['x0'] - c['x0']) < 1 and abs(r['x1'] - c['x1']) < 1
                                                 and c['bottom'] - 3 <= r['top'] <= c['bottom'] + 1 for r in rules):
            c['text'] = {'<': '\u2264', '>': '\u2265'}[c['text']]
    page.get_textmap.cache_clear()
    lines = page.extract_text_lines(x_tolerance=X_TOL, return_chars=True)
    moved = False
    for small in lines:
        cs = [c for c in small['chars'] if c['text'].strip()]
        if not cs:
            continue
        for host in lines:
            hs = [c for c in host['chars'] if c['text'].strip()]
            if host is small or not hs:
                continue
            size = statistics.median(c['size'] for c in hs)
            fam = collections.Counter(family(c['fontname']) for c in hs).most_common(1)[0][0]
            if (all(c['size'] <= SUBSCRIPT_SIZE * size and family(c['fontname']) == fam for c in cs)
                    and host['top'] < small['top'] < host['bottom'] and small['bottom'] <= host['bottom'] + size / 2
                    and host['x0'] <= small['x0'] and small['x1'] <= host['x1']
                    and any(abs(c['x1'] - cs[0]['x0']) <= 1.5 for c in hs)):
                for c in small['chars']:
                    c['doctop'] += host['top'] - c['top']
                    c['top'], c['bottom'] = host['top'], host['bottom']
                moved = True
                break
    if moved:
        page.get_textmap.cache_clear()
    page.printed_chars_done = True


def line_record(line: dict, page_no: int, idx: int, width: float, height: float) -> dict:
    chars = [c for c in line['chars'] if c['text'].strip()]
    if not chars:
        raise ValueError(f'empty line on page {page_no}')
    first = chars[0]
    return {
        'page': page_no,
        'lid': f'{page_no}:{idx}',
        'page_width': width,
        'page_height': height,
        'x1': round(line['x1'], 1),
        'top': round(line['top'], 1),
        'bottom': round(line['bottom'], 1),
        'x0': round(line['x0'], 1),
        'text': line['text'],
        'size': round(first['size'], 1),
        'family': family(first['fontname']),
        'all_bold': all(is_bold(c['fontname']) for c in chars),
        'first_symbol': first['text'] in BULLET_CHARS or (family(first['fontname']) == 'Symbol' and (
            first['text'] == '\u2212' or '\ue000' <= first['text'] <= '\uf8ff')),
        'bold_label': bold_label(line['text'], chars),
    }


def bold_label(text: str, chars: list):
    """'Label' when the line starts with 'Label:' printed bold (colon included) and a value follows on the line."""
    i = text.find(':')
    if i <= 0:
        return None
    label, value = text[:i].strip(), text[i + 1:].strip()
    if not value or not LABEL.fullmatch(label):
        return None
    k = len(re.sub(r'\s', '', text[:i + 1]))
    if k > len(chars) or not all(is_bold(c['fontname']) for c in chars[:k]):
        return None
    return label


def inside(line: dict, bbox) -> bool:
    x0, top, x1, bottom = bbox
    mid = (line['top'] + line['bottom']) / 2
    return top - 1 <= mid <= bottom + 1 and x0 - 2 <= line['x0'] <= x1


def read_pages(pdf_path: Path):
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        running = borderless.running_ys(pdf.pages)
        for i, p in enumerate(pdf.pages, start=1):
            printed_chars(p)
            tol = {'x_tolerance': X_TOL}
            raw = [l for l in p.extract_text_lines(return_chars=True, **tol) if l['text'].strip()]
            words = [w for l in raw for w in l['text'].split() if w.isalpha()]
            if len(words) >= 20 and sum(1 for w in words if len(w) == 1) > 0.35 * len(words):
                area = p.width * p.height
                raster = any((im['x1'] - im['x0']) * (im['bottom'] - im['top']) >= MAX_IMAGE_SHARE * area for im in p.images)
                tol = {'x_tolerance_ratio': X_TOL_RATIO_OCR} if raster else {'x_tolerance': X_TOL_SPACED}
                raw = [l for l in p.extract_text_lines(return_chars=True, **tol) if l['text'].strip()]
            lines = [line_record(l, i, k, p.width, p.height) for k, l in enumerate(raw)]
            if 'x_tolerance_ratio' in tol:
                for x in lines:
                    x['ocr_page'] = True
            tables = []
            for t in p.find_tables():
                cells = [c for row in t.extract() for c in row]
                ncols = max(len(row) for row in t.extract())
                tables.append({'bbox': [round(v, 1) for v in t.bbox], 'ncols': ncols,
                               'text': ' '.join((c or '').strip() for c in cells).strip()})
            images = [[im['x0'], im['top'], im['x1'], im['bottom']] for im in p.images]
            for bb in borderless.regions(p, running, [t['bbox'] for t in tables], images, X_TOL):
                tables.append({'bbox': bb, 'ncols': 2, 'text': '', 'borderless': True})
            pages.append({'page': i, 'width': p.width, 'height': p.height, 'lines': lines,
                          'tables': tables, 'has_images': bool(p.images), **tol,
                          'images': [[round(im['x0'], 1), round(im['top'], 1), round(im['x1'], 1),
                                      round(im['bottom'], 1)] for im in p.images]})
    return pages


def body_family(pages) -> str:
    counts = collections.Counter(l['family'] for p in pages for l in p['lines'])
    return counts.most_common(1)[0][0]


def norm_furniture(text: str) -> str:
    return re.sub(r'\d+', '#', re.sub(r'\s+', '', text))


def in_zone(l, p):
    return l['top'] < HEADER_ZONE * p['height'] or l['top'] > (1 - HEADER_ZONE) * p['height']


def furniture_patterns(pages) -> set:
    """Running header/footer lines = lines in the top or bottom zone whose text (digits masked, spaces removed)
    repeats on most pages, or on most pages of a run of 10+ pages (one protocol version in a joined document)."""
    occ = collections.defaultdict(list)
    for p in pages:
        seen = {norm_furniture(l['text']) for l in p['lines'] if in_zone(l, p)}
        for k in seen:
            occ[k].append(p['page'])
    return {k for k, pgs in occ.items() if len(pgs) >= REPEAT_SHARE * len(pages)
            or (len(pgs) >= RUN_MIN_PAGES and len(pgs) >= RUN_SHARE * (pgs[-1] - pgs[0] + 1))}


def edge_lines(page: dict, patterns: set) -> list:
    """Lines just outside the zone that touch the running header (below it) or footer (above it): within EDGE_GAP
    of a header/footer line, chained."""
    lines = sorted(page['lines'], key=lambda l: l['top'])
    furn = [l for l in lines if in_zone(l, page) and norm_furniture(l['text']) in patterns]
    edge = []
    top = [l['top'] for l in furn if l['top'] < page['height'] / 2]
    if top:
        last = max(top)
        for l in lines:
            if not in_zone(l, page) and 0 < l['top'] - last <= EDGE_GAP:
                edge.append(l)
                last = l['top']
    bottom = [l['top'] for l in furn if l['top'] > page['height'] / 2]
    if bottom:
        first = min(bottom)
        for l in reversed(lines):
            if not in_zone(l, page) and 0 < first - l['top'] <= EDGE_GAP:
                edge.append(l)
                first = l['top']
    return edge


def edge_patterns(pages, patterns: set) -> set:
    """Patterns of edge lines that repeat on 40% of all pages."""
    counts = collections.Counter()
    for p in pages:
        counts.update({norm_furniture(l['text']) for l in edge_lines(p, patterns)})
    return {k for k, n in counts.items() if n >= REPEAT_SHARE * len(pages)}


def page_number_rule(pages, patterns):
    """The page number is the number, in one running header/footer pattern, that rises by one per page: the
    (pattern, number position) whose value minus the physical page is the same on most pages. Returns
    {page: printed label} or {} when no pattern qualifies."""
    occ = collections.defaultdict(dict)
    for p in pages:
        for l in p['lines']:
            if not in_zone(l, p):
                continue
            key = norm_furniture(l['text'])
            if key not in patterns and not re.fullmatch(r'#', key):
                continue
            # numbers as printed: spaces separate them ('LY3298176 95' is two numbers, not 329817695)
            for k, num in enumerate(re.findall(r'\d+', l['text'])):
                occ[(key, k)][p['page']] = int(num)
    best, best_n = None, 0
    for cand, vals in occ.items():
        offsets = collections.Counter(v - pg for pg, v in vals.items())
        off, n = offsets.most_common(1)[0]
        if n > best_n:
            best, best_n = (cand, off), n
    if best is None or best_n < max(5, 0.5 * len(pages)):
        return {}
    (cand, off) = best
    return {pg: str(v) for pg, v in occ[cand].items() if v - pg == off}


def shifted_line(page: dict, patterns: set) -> list:
    """First or last line of the page, outside the zone but in the top/bottom SHIFT_ZONE, with a header/footer
    pattern."""
    lines = sorted(page['lines'], key=lambda l: l['top'])
    if not lines:
        return []
    ends = lines[:1] if len(lines) == 1 else [lines[0], lines[-1]]
    return [l for l in ends
            if not in_zone(l, page) and norm_furniture(l['text']) in patterns
            and (l['top'] < SHIFT_ZONE * page['height'] or l['top'] > (1 - SHIFT_ZONE) * page['height'])]


def shifted_patterns(pages, patterns: set) -> set:
    """Patterns of shifted lines that sit there on RUN_MIN_PAGES or more pages."""
    counts = collections.Counter()
    for p in pages:
        counts.update({norm_furniture(l['text']) for l in shifted_line(p, patterns)})
    return {k for k, n in counts.items() if n >= RUN_MIN_PAGES}


def split_furniture(page: dict, patterns: set, edge_pats: set, shift_pats: set):
    """Remove running header and page-number footer.
    Returns (content lines, header text, printed page label, has_header)."""
    lines = page['lines']
    edge = [l for l in edge_lines(page, patterns) if norm_furniture(l['text']) in edge_pats]
    edge += [l for l in shifted_line(page, patterns) if norm_furniture(l['text']) in shift_pats]
    header = [l for l in lines if (in_zone(l, page) and norm_furniture(l['text']) in patterns) or l in edge]
    rest = [l for l in lines if l not in header]
    label = None
    footer = []
    if rest and rest[-1]['top'] > page['height'] - 80 and (
            re.fullmatch(r'\d+', rest[-1]['text'].strip()) or PAGE_OF.search(rest[-1]['text'])):
        footer = [rest[-1]]
        rest = rest[:-1]
    for l in header + footer:
        m = PAGE_OF.search(l['text'])
        if m:
            label = m.group(1)
    if label is None and footer and re.fullmatch(r'\d+', footer[0]['text'].strip()):
        label = footer[0]['text'].strip()
    text = ' | '.join(l['text'] for l in header + footer) or None
    return rest, text, label, bool(header)


def classify_regions(page: dict, content: list, body_fam: str):
    """Assign table / redaction / figure regions on one page. Returns list of regions with their lines."""
    tables = page['tables']
    outer = []
    for t in tables:
        nested = any(o is not t and o['bbox'][0] <= t['bbox'][0] and o['bbox'][1] <= t['bbox'][1]
                     and o['bbox'][2] >= t['bbox'][2] and o['bbox'][3] >= t['bbox'][3] for o in tables)
        if not nested:
            outer.append(t)
    regions = []
    for t in outer:
        kind = 'redaction' if t['ncols'] == 1 and t['text'] in ('', 'CCI') else 'table'
        regions.append({'kind': kind, 'bbox': t['bbox'], 'lines': [], 'nested_redactions': 0,
                        'borderless': t.get('borderless', False)})
    for t in tables:
        if t not in outer and t['ncols'] == 1 and t['text'] in ('', 'CCI'):
            for r in regions:
                if r['kind'] == 'table' and inside({'top': t['bbox'][1], 'bottom': t['bbox'][3], 'x0': t['bbox'][0]},
                                                    r['bbox']):
                    r['nested_redactions'] += 1
    return regions


def assign_lines(page: dict, content: list, body_fam: str, body_size: float):
    regions = classify_regions(page, content, body_fam)
    items = []  # ordered by top: ('line', line) or ('region', region)
    placed = set()
    for r in regions:
        for idx, l in enumerate(content):
            if idx in placed or not inside(l, r['bbox']):
                continue
            if r['kind'] == 'redaction' and l['text'].strip() not in REDACTION_LABELS:
                continue
            r['lines'].append(l)
            placed.add(idx)
    figure = None
    for idx, l in enumerate(content):
        if idx in placed:
            continue
        if l['text'].strip() in REDACTION_LABELS and (l['size'] != body_size or l['family'] != body_fam):
            items.append((l['top'], {'kind': 'redaction', 'bbox': None, 'lines': [l], 'nested_redactions': 0}))
            continue
        if page['has_images'] and l['family'] not in (body_fam, 'Symbol') and (
                (heading_kind(l, body_size) or ('',))[0] != 'numbered'):
            if figure is None:
                figure = {'kind': 'figure', 'bbox': None, 'lines': [], 'nested_redactions': 0}
                area = page['width'] * page['height']
                scans = [im for im in page['images'] if (im[2] - im[0]) * (im[3] - im[1]) >= MAX_IMAGE_SHARE * area]
                if scans:
                    figure['scan_bbox'] = scans[0]
                items.append((l['top'], figure))
            figure['lines'].append(l)
            continue
        items.append((l['top'], l))
    for r in regions:
        if figure is not None and r['kind'] == 'table':
            overlaps_image = any(r['bbox'][0] < im[2] and r['bbox'][2] > im[0] and r['bbox'][1] < im[3]
                                 and r['bbox'][3] > im[1] for im in page['images'])
            if overlaps_image:
                figure['lines'] += r['lines']
                figure['absorbed_tables'] = figure.get('absorbed_tables', 0) + 1
                continue
        top = r['bbox'][1]
        items.append((top, r))
    if figure is None and content:
        area = page['width'] * page['height']
        pictures = []
        for im in sorted(page['images'], key=lambda b: (b[1], b[0])):
            for pic in pictures:
                if (im[0] <= pic[2] + TILE_GAP and pic[0] <= im[2] + TILE_GAP
                        and im[1] <= pic[3] + TILE_GAP and pic[1] <= im[3] + TILE_GAP):
                    pic[:] = [min(pic[0], im[0]), min(pic[1], im[1]), max(pic[2], im[2]), max(pic[3], im[3])]
                    break
            else:
                pictures.append(list(im))
        for im in pictures:
            share = (im[2] - im[0]) * (im[3] - im[1]) / area
            if share < MIN_IMAGE_SHARE or share >= MAX_IMAGE_SHARE:
                continue
            if any(r['kind'] == 'table' and r['bbox'][0] < im[2] and r['bbox'][2] > im[0] and r['bbox'][1] < im[3]
                   and r['bbox'][3] > im[1] for r in regions):
                continue
            items.append((im[1], {'kind': 'figure', 'bbox': im, 'lines': [], 'nested_redactions': 0}))
    items.sort(key=lambda x: x[0])
    return [x[1] for x in items]


def heading_kind(l: dict, body_size: float):
    if not l['all_bold'] or l['first_symbol']:
        return None
    text = l['text'].strip()
    if CONNECTOR.match(text):
        return None
    m = NUM_HEADING.match(text)
    if m:
        return ('numbered', m.group(1), m.group(2))
    words = text.split()
    if text.endswith(':') or (':' not in text and len(words) <= 8 and not text.endswith('.')):
        return ('unnumbered', None, text.rstrip(':').strip() if text.endswith(':') else text)
    return None


def toc_key(label: str, title: str) -> str:
    return label.rstrip('.') + ' ' + re.sub(r'[^0-9a-z]', '', title.lower())


def toc_keys(*roots) -> set:
    """Label + title of every TOC entry found so far under the given containers."""
    keys = set()
    stack = list(roots)
    while stack:
        n = stack.pop()
        if n.get('kind') == 'toc_entry' and n.get('label'):
            keys.add(toc_key(n['label'], n['title']))
        stack.extend(n.get('children', []))
    return keys


def last_list(holder: dict):
    """The last list printed directly in holder, or None."""
    return next((c for c in reversed(holder['children']) if c['kind'] == 'list'), None)


def item_owner(lst: dict, l: dict):
    """The open item an unmarked line is printed under: the deepest item on the open-item chain (nesting by printed
    indent, as in mint.nest_items) whose marker line starts more than 3 pt left of the line. None if there is none."""
    stack = []
    for it in lst['items']:
        while stack and it['x0'] <= stack[-1]['x0'] + 3:
            stack.pop()
        stack.append(it)
    for it in reversed(stack):
        if l['x0'] > it['x0'] + 3:
            return it
    return None


def connector_owner(lst: dict, l: dict) -> dict:
    """The item a connector line goes in. The connector joins alternatives printed as sibling items, so it goes in the
    parent of the item it follows at its own indent (the deepest open item whose marker starts at most 3 pt right of
    the line), where it takes its place among the sub-items in reading order. Parent as in mint.nest_items: the item
    with the same number for a labelled sub-criterion ('8.' for '8a.'), else the open item printed more than 3 pt to
    the left. With no parent (a top-level item), the item it follows; with no such item, the last item."""
    stack = []
    for it in lst['items']:
        while stack and it['x0'] <= stack[-1]['x0'] + 3:
            stack.pop()
        stack.append(it)
    sib = next((it for it in reversed(stack) if it['x0'] <= l['x0'] + 3), None)
    if sib is None:
        return lst['items'][-1]
    m = LETTERED.fullmatch(sib['marker'] or '')
    if m:
        base = m.group(1) + m.group(2) + m.group(3)
        k = lst['items'].index(sib)
        parent = next((it for it in reversed(lst['items'][:k]) if it['marker'] == base), None)
        if parent is not None:
            return parent
    parent = next((it for it in reversed(stack[:stack.index(sib)]) if it['x0'] + 3 < sib['x0']), None)
    return parent if parent is not None else sib


def successor(last: tuple, key: tuple) -> bool:
    """key is the next heading number after last: next sibling at some level, or first child."""
    if key == last + (1,):
        return True
    return any(key == last[:i] + (last[i] + 1,) for i in range(len(last)))


def build(pdf_path: Path) -> dict:
    pages = read_pages(pdf_path)
    body_fam = body_family(pages)
    body_size = collections.Counter(l['size'] for p in pages for l in p['lines']
                                    if l['family'] == body_fam).most_common(1)[0][0]
    pitch = 14.0 * body_size / 12.0

    doc = {'source_file': pdf_path.name, 'body_font': [body_fam, body_size], 'pages': [], 'cover': None,
           'front': [], 'body': [], 'appended': [], 'review': [], 'content_line_ids': [], 'line_text': {}, 'rules': __doc__}
    patterns = furniture_patterns(pages)
    edge_pats = edge_patterns(pages, patterns)
    shift_pats = shifted_patterns(pages, patterns)
    rule_labels = page_number_rule(pages, patterns)
    doc['page_number_rule'] = 'running header/footer number rising by one per page' if rule_labels else 'fallback'
    labelled = []
    per_page = {}
    has_header = {}
    for p in pages:
        content, header, label, hh = split_furniture(p, patterns, edge_pats, shift_pats)
        if rule_labels:
            label = rule_labels.get(p['page'])
        has_header[p['page']] = hh
        doc['pages'].append({'page': p['page'], 'printed_label': label, 'header': header,
                             'orientation': 'landscape' if p['width'] > p['height'] else 'portrait',
                             'image_only': p['has_images'] and not content})
        per_page[p['page']] = content
        if label is not None:
            labelled.append(p['page'])
    last_labelled = max(labelled) if labelled else len(pages)

    stream = []
    for p in pages:
        content = per_page[p['page']]
        doc['content_line_ids'] += [l['lid'] for l in content]
        for l in content:
            doc['line_text'][l['lid']] = l['text']
            if re.search(r'[\x00-\x08\x0b-\x1f]', l['text']):
                doc['review'].append({'page': p['page'], 'line': l['lid'],
                                      'issue': 'unmapped glyphs in the text layer (likely a formula set over text)'})
        label = doc['pages'][p['page'] - 1]['printed_label']
        if p['page'] == 1 and label is None and content and (
                all(l['family'] != body_fam for l in content)
                or (not has_header[1] and sum(has_header.values()) >= REPEAT_SHARE * len(pages))):
            doc['cover'] = {'page': 1, 'kind': 'cover', 'family': content[0]['family'],
                            'lines': [l['text'] for l in content], 'line_ids': [l['lid'] for l in content]}
            continue
        if label is None and p['page'] > last_labelled:
            page_node = {'kind': 'appended_page', 'page': p['page'], 'children': [],
                         'family': content[0]['family'] if content else None}
            for l in content:
                t = l['text'].strip()
                if t in REDACTION_LABELS:
                    page_node['children'].append({'kind': 'redaction', 'page': p['page'], 'label': t,
                                                  'raw_lines': [t], 'line_ids': [l['lid']]})
                else:
                    page_node['children'].append({'kind': 'paragraph', 'lines': [t], 'pages': [p['page']],
                                                  'line_ids': [l['lid']]})
            doc['appended'].append(page_node)
            continue
        first = True
        for item in assign_lines(p, content, body_fam, body_size):
            stream.append((p['page'], item, first))
            first = False

    root_front = {'kind': 'container', 'children': doc['front']}
    root_body = {'kind': 'container', 'children': doc['body']}
    st = {'in_body': False, 'stack': [], 'current': None, 'front_top': None, 'sub': None, 'para': None,
          'lst': None, 'last_line': None, 'toc': None, 'box': None, 'heading': None, 'caption': None,
          'toc_wrap': None}
    st['scopes'] = [{'owner': root_body, 'last': None, 'stack': []}]
    st['stack'] = st['scopes'][0]['stack']

    def target():
        if st['sub'] is not None:
            return st['sub']
        if st['current'] is not None:
            return st['current']
        return root_body if st['in_body'] else root_front

    def touch(page_no):
        for n in (st['sub'], st['sub'] and st['sub']['_parent'], st['current']):
            if n is not None:
                n['last_page'] = max(n['last_page'], page_no)
        for sc in st['scopes']:
            for _, s_ in sc['stack']:
                s_['last_page'] = max(s_['last_page'], page_no)

    def close_text():
        flush_toc_wrap()
        st['para'] = None
        st['lst'] = None

    def fold_label_line():
        """A sub-heading printed as 'Label:' holding exactly one paragraph is one labelled item (value under the label)."""
        sub = st['sub']
        if sub is None or not sub.get('colon'):
            return
        kids = sub['children']
        if len(kids) == 1 and kids[0]['kind'] == 'paragraph':
            parent = sub['_parent']
            item = {'kind': 'labelled', 'label': sub['title'], 'lines': kids[0]['lines'], 'pages': sorted(
                    set([sub['first_page']] + kids[0]['pages'])), 'line_ids': sub['line_ids'] + kids[0]['line_ids'],
                    'layout': 'value under label line'}
            parent['children'][parent['children'].index(sub)] = item
            st['sub'] = None
            if st['para'] is kids[0]:
                st['para'] = item

    def flush_toc_wrap():
        """A TOC line that was not completed by a dot-leader line stays a paragraph of the TOC (never dropped)."""
        w = st['para']
        if w is not None and w.get('kind') == 'toc_wrap':
            target()['children'].append({'kind': 'paragraph', 'lines': [w['raw']], 'pages': [w['page']],
                                         'line_ids': w['line_ids']})
            st['para'] = None

    def take_caption(node):
        cap = st['caption']
        if cap is not None:
            node['caption'] = cap['text']
            node['caption_page'] = cap['page']
            node['caption_lid'] = cap['lid']
            node['caption_lids'] = cap.get('lids', [cap['lid']])
            node['line_ids'] = node['caption_lids'] + node['line_ids']
            st['caption'] = None

    def flush_caption():
        # a caption line not followed by a box stays a paragraph
        cap = st['caption']
        if cap is not None:
            target()['children'].append({'kind': 'paragraph', 'lines': [cap['text']], 'pages': [cap['page']],
                                         'line_ids': cap.get('lids', [cap['lid']])})
            st['caption'] = None

    def is_line(x):
        return isinstance(x, dict) and 'lid' in x

    for idx, (page_no, item, first_on_page) in enumerate(stream):
        nxt = stream[idx + 1] if idx + 1 < len(stream) else None
        if isinstance(item, dict) and item.get('kind') in ('table', 'redaction', 'figure'):
            fold_label_line()
            close_text()
            st['heading'] = None
            touch(page_no)
            lids = [l['lid'] for l in item['lines']]
            box = st['box']
            if item['kind'] == 'table':
                if (box is not None and box['kind'] == 'table' and first_on_page
                        and box['last_page'] == page_no - 1 and box['_parent'] is target()):
                    box['last_page'] = page_no
                    box['pages'].append(page_no)
                    box['bboxes'].append([page_no] + list(item['bbox']))
                    box['raw_lines'] += [l['text'] for l in item['lines']]
                    box['line_ids'] += lids
                    box['nested_redactions'] += item['nested_redactions']
                    if item.get('borderless'):
                        box.setdefault('borderless_pages', []).append(page_no)
                    continue
                node = {'kind': 'table', 'first_page': page_no, 'last_page': page_no, 'pages': [page_no],
                        'bboxes': [[page_no] + list(item['bbox'])],
                        'raw_lines': [l['text'] for l in item['lines']], 'line_ids': lids, 'notes': [],
                        'nested_redactions': item['nested_redactions'], '_parent': target()}
                if item.get('borderless'):
                    node['borderless_pages'] = [page_no]
                take_caption(node)
                target()['children'].append(node)
                st['box'] = node
            elif item['kind'] == 'figure':
                if (item.get('scan_bbox') and box is not None and box['kind'] == 'table' and first_on_page
                        and box['last_page'] == page_no - 1 and box['_parent'] is target()):
                    box['last_page'] = page_no
                    box['pages'].append(page_no)
                    box['bboxes'].append([page_no] + list(item['scan_bbox']))
                    box['raw_lines'] += [l['text'] for l in item['lines']]
                    box['line_ids'] += lids
                    doc['review'].append({'page': page_no, 'issue': 'table box continued on a scanned page; '
                                                                    'its text is the OCR layer of the image'})
                    continue
                node = {'kind': 'figure', 'page': page_no, 'raw_lines': [l['text'] for l in item['lines']],
                        'line_ids': lids, 'absorbed_tables': item.get('absorbed_tables', 0), 'notes': [],
                        '_parent': target()}
                take_caption(node)
                target()['children'].append(node)
                st['box'] = node
            else:
                label = item['lines'][0]['text'].strip() if item['lines'] else None
                node = {'kind': 'redaction', 'page': page_no, 'label': label,
                        'raw_lines': [l['text'] for l in item['lines']], 'line_ids': lids}
                target()['children'].append(node)
            st['last_line'] = None
            continue

        l = item
        text = l['text'].strip()
        in_toc = st['toc'] is not None and st['current'] is st['toc']
        if not in_toc and l['all_bold'] and CAPTION.match(text):
            flush_caption()
            close_text()
            st['caption'] = {'text': text, 'lid': l['lid'], 'page': page_no}
            st['heading'] = None
            st['last_line'] = l
            continue
        # a caption that starts with the label alone ('Table 5-0'): the bold title lines directly under it (up to 3)
        cap = st['caption']
        if (cap is not None and cap.get('label_start') and len(cap['lids']) < 4 and cap['page'] == page_no
                and l['all_bold'] and not CAPTION.match(text) and not CAPTION_LABEL.match(text)
                and not NUM_HEADING.match(text)):
            cap['text'] = cap['text'] + ' ' + text
            cap['lids'] = cap['lids'] + [l['lid']]
            st['last_line'] = l
            continue
        if (not in_toc and l['all_bold'] and CAPTION_LABEL.match(text) and nxt is not None and is_line(nxt[1])
                and nxt[0] == page_no and nxt[1]['all_bold']):
            flush_caption()
            close_text()
            st['caption'] = {'text': text, 'lid': l['lid'], 'lids': [l['lid']], 'page': page_no, 'label_start': True}
            st['heading'] = None
            st['last_line'] = l
            continue
        flush_caption()
        # TOC evidence wherever it is printed: a dot-leader line is a TOC entry; a line directly followed by one on
        # the same page (and not itself one) is the first half of a wrapped entry
        if not in_toc:
            if TOC_DOTS.search(text) and TOC_ENTRY.match(text):
                fold_label_line()
                close_text()
                if not st['in_body'] and st['toc'] is None and st['front_top'] is not None:
                    # a TOC without a title line of its own ends the open front-matter section
                    st['front_top'] = None
                    st['current'] = None
                    st['sub'] = None
                m = TOC_ENTRY.match(text)
                entry = {'kind': 'toc_entry', 'label': m.group(1), 'title': m.group(2).strip(),
                         'printed_page': m.group(3), 'page': page_no, 'line_ids': [l['lid']]}
                w = st['toc_wrap']
                if w is not None:
                    entry['title'] = (w['text'] + ' ' + entry['title']).strip()
                    entry['label'] = w['label'] or entry['label']
                    entry['line_ids'] = w['line_ids'] + entry['line_ids']
                    st['toc_wrap'] = None
                target()['children'].append(entry)
                st['heading'] = None
                st['last_line'] = l
                continue
            if (text.rstrip(':').strip().lower() not in TOC_TITLES
                    and nxt is not None and is_line(nxt[1]) and nxt[0] == page_no and TOC_DOTS.search(nxt[1]['text'].strip())
                    and TOC_ENTRY.match(nxt[1]['text'].strip())):
                mm = re.match(r'^(?:(\d+(?:\.\d+)*)\.?\s+)?(\D.*)$', text) or re.match(r'^()(.+)$', text)
                st['toc_wrap'] = {'label': mm.group(1) or None, 'text': mm.group(2), 'line_ids': [l['lid']]}
                st['last_line'] = l
                continue
        h = heading_kind(l, body_size)
        # a letter-spaced OCR text layer over a raster page carries no bold: a numbered line there is a heading when
        # its label and title match a TOC entry
        if h is None and l.get('ocr_page') and not in_toc and not l['first_symbol']:
            m = NUM_HEADING.match(text)
            if m and toc_key(m.group(1), m.group(2)) in toc_keys(root_front, root_body):
                h = ('numbered', m.group(1), m.group(2))
        if h and in_toc:
            nxt_dots = (nxt is not None and is_line(nxt[1]) and nxt[0] == page_no
                        and TOC_DOTS.search(nxt[1]['text'].strip()) is not None)
            # a numbered heading with no dot leader on its line or the next one ends the TOC, whatever its size;
            # other heading-like lines inside the TOC stay TOC text unless printed larger than body text
            if h[0] == 'numbered' and not TOC_DOTS.search(text) and not nxt_dots:
                flush_toc_wrap()
            elif l['size'] <= body_size:
                h = None
        # wrapped heading title: bold line, same size, directly under a heading line
        hd = st['heading']
        if (hd is not None and l['all_bold'] and abs(l['size'] - hd['heading_size']) < 0.2
                and st['last_line'] is not None and st['last_line']['page'] == page_no
                and l['top'] - st['last_line']['top'] < 1.3 * pitch * l['size'] / body_size
                and not NUM_HEADING.match(text) and not in_toc):
            hd['title'] = (hd['title'] + ' ' + text).strip()
            hd['line_ids'].append(l['lid'])
            st['last_line'] = l
            continue
        if h and h[0] == 'unnumbered' and h[2].strip().lower() in TOC_TITLES and not in_toc:
            fold_label_line()
            close_text()
            node = {'kind': 'section', 'label': None, 'title': h[2], 'level': 1, 'first_page': page_no,
                    'last_page': page_no, 'children': [], 'heading_size': l['size'], 'line_ids': [l['lid']]}
            root_front['children'].append(node)
            st['toc'] = node
            st['current'] = node
            st['sub'] = None
            st['heading'] = node
            st['last_line'] = l
            continue
        if h:
            fold_label_line()
            close_text()
            st['box'] = None
            kind, label, title = h
            node = None
            if kind == 'numbered':
                st['in_body'] = True
                st['front_top'] = None
                level = label.count('.') + 1
                node = {'kind': 'section', 'label': label, 'title': title, 'level': level,
                        'first_page': page_no, 'last_page': page_no, 'children': [], 'heading_size': l['size'],
                        'line_ids': [l['lid']]}
                key = tuple(int(x) for x in label.split('.'))
                scopes = st['scopes']
                chosen = next((sc for sc in reversed(scopes) if sc['last'] is None or successor(sc['last'], key)), None)
                if chosen is None:
                    inner = scopes[-1]
                    if key > inner['last']:
                        chosen = inner
                    else:
                        owner = st['current'] if st['current'] is not None else root_body
                        chosen = {'owner': owner, 'last': None, 'stack': [], 'start': True}
                        scopes.append(chosen)
                        doc['review'].append({'page': page_no, 'issue': f'numbering restarts at {label} inside '
                                              f"{owner.get('label') or owner.get('title') or 'body'!r}: own scope"})
                while scopes[-1] is not chosen:
                    scopes.pop()
                stack = chosen['stack']
                while stack and stack[-1][0] >= level:
                    stack.pop()
                parent = stack[-1][1] if stack else chosen['owner']
                if (stack and stack[-1][0] != level - 1) or (not stack and level != 1):
                    doc['review'].append({'page': page_no, 'issue': f'heading {label} skips a level'})
                if chosen is not scopes[0]:
                    node['scoped'] = True
                    if chosen.get('start') and not stack:
                        node['scope_start'] = True
                chosen['last'] = key
                st['stack'] = stack
                parent['children'].append(node)
                stack.append((level, node))
                st['current'] = node
                st['sub'] = None
            elif not st['in_body'] and first_on_page and l['size'] >= body_size:
                node = {'kind': 'section', 'label': None, 'title': title, 'level': 1,
                        'first_page': page_no, 'last_page': page_no, 'children': [], 'heading_size': l['size'],
                        'line_ids': [l['lid']]}
                root_front['children'].append(node)
                st['front_top'] = node
                st['current'] = node
                st['sub'] = None
                if title.lower() == 'table of contents':
                    st['toc'] = node
            elif st['current'] is not None:
                fold_label_line()
                # a sub-heading in smaller type under an unnumbered sub-heading set in its section's heading size
                # (a heading whose number is not in the text layer) is a sub-heading of that one
                holder = st['current']
                last = holder['children'][-1] if holder['children'] else None
                if (st['in_body'] and holder.get('heading_size') and last is not None
                        and last['kind'] == 'subsection'
                        and abs(last['heading_size'] - holder['heading_size']) <= SAME_SIZE
                        and l['size'] < last['heading_size'] - SMALLER_SIZE):
                    holder = last
                node = {'kind': 'subsection', 'label': None, 'title': title, 'first_page': page_no,
                        'last_page': page_no, 'children': [], 'heading_size': l['size'], 'family': l['family'],
                        'line_ids': [l['lid']], 'colon': l['text'].strip().endswith(':'),
                        '_parent': holder}
                holder['children'].append(node)
                st['sub'] = node
            if node is not None:
                st['heading'] = node
                st['last_line'] = l
                continue
        st['heading'] = None

        # a sub-heading set in a non-body family ends where the body family resumes
        if (st['sub'] is not None and st['sub'].get('family') not in (None, body_fam)
                and l['family'] == body_fam):
            st['sub'] = None
            close_text()
        holder = target()
        touch(page_no)

        # sub- or superscript printed as its own small line inside a paragraph: inline, not a block
        para0, last0 = st['para'], st['last_line']
        if (para0 is not None and 'lines' in para0 and last0 is not None and last0['page'] == page_no
                and l['size'] < 0.75 * body_size
                and len(text.split()) <= 2 and abs(l['top'] - last0['top']) < pitch and st['box'] is None):
            para0['lines'][-1] = para0['lines'][-1] + text
            para0['line_ids'].append(l['lid'])
            continue
        box = st['box']
        if box is not None and l['size'] < body_size and box['_parent'] is holder:
            prev = box.get('_note_last')
            right = box['bboxes'][-1][3] if box['kind'] == 'table' else l['page_width'] - 72 - 45
            wraps = (prev is not None and prev['page'] == page_no and not NOTE_START.match(text)
                     and (l['top'] - prev['top']) <= 1.6 * pitch * (l['size'] / body_size)
                     and (text[:1].islower() or prev['text'].rstrip().endswith((';', ','))
                          or (prev['x1'] >= right - 20 and not prev['text'].rstrip().endswith('.'))))
            if wraps:
                box['notes'][-1] = join_lines([box['notes'][-1], text])
                box['note_groups'][-1].append(l['lid'])
            else:
                box['notes'].append(text)
                box.setdefault('note_pages', []).append(page_no)
                box.setdefault('note_groups', []).append([l['lid']])
            box.setdefault('note_lids', []).append(l['lid'])
            box['line_ids'].append(l['lid'])
            box['_note_last'] = l
            st['last_line'] = l
            continue
        st['box'] = None

        if in_toc:
            m = TOC_ENTRY.match(text)
            para = st['para']
            if m:
                entry = {'kind': 'toc_entry', 'label': m.group(1), 'title': m.group(2).strip(),
                         'printed_page': m.group(3), 'page': page_no, 'line_ids': [l['lid']]}
                if para is not None and para.get('kind') == 'toc_wrap':
                    entry['title'] = (para['text'] + ' ' + entry['title']).strip()
                    entry['label'] = para['label'] or entry['label']
                    entry['line_ids'] = para['line_ids'] + entry['line_ids']
                    st['para'] = None
                holder['children'].append(entry)
            else:
                flush_toc_wrap()
                mm = re.match(r'^(?:(\d+(?:\.\d+)*)\.?\s+)?(\D.*)$', text) or re.match(r'^()(.+)$', text)
                st['para'] = {'kind': 'toc_wrap', 'label': mm.group(1), 'text': mm.group(2),
                              'line_ids': [l['lid']], 'raw': text, 'page': page_no}
            st['last_line'] = l
            continue

        if l['bold_label'] and not l['first_symbol']:
            if st['sub'] is not None and st['sub'].get('colon'):
                fold_label_line()
                st['sub'] = None
                holder = target()
            value = text[text.find(':') + 1:].strip()
            para = {'kind': 'labelled', 'label': l['bold_label'], 'lines': [value], 'pages': [page_no],
                    'line_ids': [l['lid']], 'layout': 'label: value'}
            holder['children'].append(para)
            st['para'] = para
            st['lst'] = None
            st['last_line'] = l
            continue
        marker = None
        mm = MARKER.match(text)
        if mm and not marker_in_context(mm.group(1), last_list(holder)):
            mm = None
        if l['first_symbol']:
            marker = 'bullet'
            text = text[1:].strip()
        elif mm and not l['all_bold']:
            marker = mm.group(1)
            text = mm.group(2)
        elif (not l['all_bold'] and st['lst'] is not None and st['lst']['_parent'] is holder
              and roman_marker(text, st['lst'])):
            marker, text = roman_marker(text, st['lst'])
        elif (not l['all_bold'] and NUM_ITEM.match(text) and st['current'] is not None
              and st['current'].get('label')
              and NUM_ITEM.match(text).group(1) == st['current']['label'] + '.' + str(st['current'].get('_num_item', 0) + 1)):
            marker = NUM_ITEM.match(text).group(1)
            text = NUM_ITEM.match(text).group(2)
            st['current']['_num_item'] = st['current'].get('_num_item', 0) + 1
        in_refs = REFS_TITLE.match((holder.get('title') or '').strip()) is not None
        last = st['last_line']
        same_page = last is not None and last['page'] == page_no
        gap_break = not same_page or (l['top'] - last['top']) > 1.4 * pitch * (l['size'] / body_size)
        para, lst = st['para'], st['lst']
        # a wrapped line that begins like a marker ('2011) and ...', '13) is available ...') continues the open
        # paragraph or item when the marker can neither start a sequence nor continue one in the open list;
        # across a page break only for a number of 100 or more (a year, a study number)
        page_turn = (last is not None and last['page'] == page_no - 1 and first_on_page
                     and (marker_style(marker or '') or (None, 0))[1] >= 100)
        if (mm and marker == mm.group(1) and para is not None and (not gap_break or page_turn)
                and not marker_can_open(marker, lst if lst is not None and lst['_parent'] is holder else None)):
            marker = None
            text = mm.group(0)
            if page_turn:
                para['lines'].append(text)
                para['line_ids'].append(l['lid'])
                if page_no not in para['pages']:
                    para['pages'].append(page_no)
                if lst is not None:
                    lst['last_page'] = page_no
                st['last_line'] = l
                continue

        # a connector line ('or', 'AND', 'and/or') set apart (gap or bold) between criteria stays in the open list as
        # its own paragraph (see connector_owner); it neither ends the list nor joins a line
        if (marker is None and not in_refs and CONNECTOR.match(text) and (gap_break or l['all_bold'])
                and lst is not None and lst['_parent'] is holder and lst['items']):
            owner = connector_owner(lst, l)
            para = {'kind': 'paragraph', 'lines': [text], 'pages': [page_no], 'line_ids': [l['lid']],
                    '_connector': True}
            owner.setdefault('children', []).append(para)
            lst['last_page'] = page_no
            st['para'] = para
            st['last_line'] = l
            continue
        if marker is not None or (in_refs and (gap_break or l['x0'] < last['x0'] - 5)):
            if lst is None or lst['_parent'] is not holder:
                lst = {'kind': 'list', 'items': [], 'first_page': page_no, 'last_page': page_no,
                       '_parent': holder, 'reference_list': in_refs}
                holder['children'].append(lst)
                st['lst'] = lst
            para = {'kind': 'item', 'marker': marker, 'lines': [text], 'pages': [page_no], 'line_ids': [l['lid']],
                    'x0': l['x0']}
            lst['items'].append(para)
            lst['last_page'] = page_no
            st['para'] = para
        elif para is not None and not gap_break and not para.get('_connector'):
            para['lines'].append(text)
            para['line_ids'].append(l['lid'])
        elif (para is not None and para['kind'] == 'item' and same_page and l['x0'] > para['x0'] + 3
              and last['x1'] > last['page_width'] - 72 - 45 and not last['text'].rstrip().endswith('.')
              and not BULLETISH.match(text) and not re.match(r'^[\u201c"\']?[A-Z]', text)
              and (l['top'] - last['top']) <= 1.6 * pitch * (l['size'] / body_size)):
            para['lines'].append(text)
            para['line_ids'].append(l['lid'])
        else:
            prev_full = (last is not None and last['page'] == page_no - 1
                         and (last['x1'] > last['page_width'] - 72 - 45
                              or (text[:1].islower() and not BULLETISH.match(text) and abs(l['x0'] - last['x0']) <= 3
                                  and not last['text'].rstrip().endswith('.')))
                         and last['bottom'] > last['page_height'] - 140)
            if para is not None and prev_full and first_on_page:
                para['lines'].append(text)
                para['line_ids'].append(l['lid'])
                if page_no not in para['pages']:
                    para['pages'].append(page_no)
                if lst is not None:
                    lst['last_page'] = page_no
                st['last_line'] = l
                continue
            owner = (item_owner(lst, l) if lst is not None and lst['_parent'] is holder and not in_refs
                     and para is not None else None)
            if owner is not None:
                para = {'kind': 'paragraph', 'lines': [text], 'pages': [page_no], 'line_ids': [l['lid']]}
                owner.setdefault('children', []).append(para)
                lst['last_page'] = page_no
                st['para'] = para
                st['last_line'] = l
                continue
            st['lst'] = None
            para = {'kind': 'paragraph', 'lines': [text], 'pages': [page_no], 'line_ids': [l['lid']]}
            holder['children'].append(para)
            st['para'] = para
        st['last_line'] = l

    fold_label_line()
    flush_toc_wrap()

    def strip(n):
        n.pop('_parent', None)
        n.pop('_note_last', None)
        n.pop('_num_item', None)
        n.pop('_connector', None)
        for k in ('children', 'items'):
            for c in n.get(k, []):
                strip(c)
    for n in doc['front'] + doc['body']:
        strip(n)
    return doc


# a box note line that starts a new note: a label ('Abbreviations:', 'Note:', 'Source:', 'Key:'), a footnote sign,
# or a footnote letter or number followed by a capital ('a Screening ...', '1 Participants ...', 'b) ...')
NOTE_START = re.compile(r'^(?:(?i:abbreviations?|notes?|sources?|key|legend)\s*:|[*\u2020\u2021\u00a7\u00b6#\u01c2]|'
                        r'[a-z]\s+[A-Z0-9\u201c"(]|[a-z]\)|\([a-z]\)|\d{1,2}\s+[A-Z])')


def join_lines(lines):
    out = ''
    for s in lines:
        s = s.strip()
        if not out:
            out = s
        elif out.endswith('-'):
            out += s
        else:
            out += ' ' + s
    return out


if __name__ == '__main__':
    pdf_path, out = Path(sys.argv[1]), Path(sys.argv[2])
    doc = build(pdf_path)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    print('written', out)
