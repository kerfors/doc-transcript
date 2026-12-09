"""Borderless tables: tables printed with horizontal rules only (no vertical rules), often one rule at the top and
one at the bottom. pdfplumber's table finder needs vertical rules too, so these are found here.

Region (extract.py): between two consecutive horizontal rules on a portrait page, where
- a rule is the segments at one y (rounded) merged; it spans more than half the page width;
- a rule is not a running rule: a y with a rule on 30% or more of the pages is header/footer furniture;
- the region is at least 60 pt high, overlaps no ruled table and no picture;
- no vertical rule spans 80% or more of the region height (then it is a ruled table pdfplumber did not find);
- it holds 4 or more printed lines, at least half of them with a gap of 40 pt or more between two words;
- no dot leaders (a table of contents).
Regions passing the test that share a rule are one box.

Grid (tables.py): columns are split at x-runs at least 8 pt wide that no word covers, or that only words of at most
15% of the lines cover (a line spanning columns), except a column holding only list marks (bullets, 'a.', '1)'); a
word crossing a split joins the cells (colSpan). Rows: the bands
between inner rules (rules inside the region, at least 30% of its width) when there are any, else one row per
printed line; a line whose first-column cell is empty, whose other cells all start with a lower-case letter, and
whose row above has text in those columns, continues that row (a wrapped cell).
"""
import re
from collections import Counter

MIN_RULE_SHARE = 0.5
RUNNING_SHARE = 0.3
MIN_HEIGHT = 60
MIN_LINES = 4
COL_GAP = 40
SPLIT_MIN = 8
SPAN_SHARE = 0.15
INNER_RULE_SHARE = 0.3
VERTICAL_SHARE = 0.8
LIST_MARK = re.compile(r'^([^\w\s]|o|\(?[a-z0-9]{1,3}[.)])$')  # one sign, 'o', 'a.', '1)', '(ii)'


def rule_segments(page):
    """Horizontal rule segments (y, x0, x1) from lines and thin rects."""
    segs = [(o['top'], o['x0'], o['x1']) for o in page.lines + page.rects if abs(o['bottom'] - o['top']) < 2]
    return [(round(y), x0, x1) for y, x0, x1 in segs]


def rules(page):
    """Merged horizontal rules {y: (x0, x1)}."""
    byy = {}
    for y, x0, x1 in rule_segments(page):
        a, b = byy.get(y, (x0, x1))
        byy[y] = (min(a, x0), max(b, x1))
    return byy


def running_ys(pdf_pages):
    count = Counter()
    for p in pdf_pages:
        count.update({y for y, _, _ in rule_segments(p)})
    return {y for y, n in count.items() if n >= RUNNING_SHARE * len(pdf_pages)}


def text_lines(words):
    lines = []
    for w in sorted(words, key=lambda w: (w['top'], w['x0'])):
        if lines:
            lt = min(x['top'] for x in lines[-1])
            lb = max(x['bottom'] for x in lines[-1])
            # a sub- or superscript overlaps the line it belongs to
            if min(lb, w['bottom']) - max(lt, w['top']) >= 0.3 * (w['bottom'] - w['top']):
                lines[-1].append(w)
                continue
        lines.append([w])
    return [sorted(l, key=lambda w: w['x0']) for l in lines]


def regions(page, running, boxes, images, x_tol):
    """Borderless table regions on one pdfplumber page as [x0, top, x1, bottom]."""
    if page.width > page.height:
        return []
    byy = rules(page)
    ys = sorted(y for y, (x0, x1) in byy.items()
                if x1 - x0 > MIN_RULE_SHARE * page.width and not any(abs(y - r) <= 1 for r in running))
    if len(ys) < 2:
        return []
    words = page.extract_words(x_tolerance=x_tol)
    verticals = [o for o in page.lines + page.rects if abs(o['x1'] - o['x0']) < 2]
    found = []
    for a, b in zip(ys, ys[1:]):
        if b - a < MIN_HEIGHT:
            continue
        if any(bb[1] < b - 2 and bb[3] > a + 2 for bb in boxes + images):
            continue
        if any(min(o['bottom'], b) - max(o['top'], a) >= VERTICAL_SHARE * (b - a) for o in verticals):
            continue
        inr = [w for w in words if w['top'] > a and w['bottom'] < b]
        if any('.....' in w['text'] for w in inr):
            continue
        lines = text_lines(inr)
        two = sum(1 for l in lines if any(l[k + 1]['x0'] - l[k]['x1'] > COL_GAP for k in range(len(l) - 1)))
        if len(lines) < MIN_LINES or two < 0.5 * len(lines):
            continue
        # a short strip between this region's rule and the next rule out (a header row under a top rule, a last row
        # over a bottom rule) belongs to the table when it holds 1-3 lines
        k = ys.index(a)
        if k > 0 and a - ys[k - 1] < MIN_HEIGHT and 1 <= len(text_lines([w for w in words if ys[k - 1] < w['top'] and w['bottom'] < a])) <= 3:
            a = ys[k - 1]
        k = ys.index(b)
        if k + 1 < len(ys) and ys[k + 1] - b < MIN_HEIGHT and 1 <= len(text_lines([w for w in words if b < w['top'] and w['bottom'] < ys[k + 1]])) <= 3:
            b = ys[k + 1]
        inr = [w for w in words if w['top'] > a and w['bottom'] < b]
        xs = [byy[a][0], byy[a][1], byy[b][0], byy[b][1]] + [w['x0'] for w in inr] + [w['x1'] for w in inr]
        box = [round(min(xs), 1), float(a), round(max(xs), 1), float(b)]
        if found and found[-1][3] >= box[1]:
            prev = found[-1]
            found[-1] = [min(prev[0], box[0]), prev[1], max(prev[2], box[2]), box[3]]
        else:
            found.append(box)
    return found


def words_in(page, bbox, x_tol):
    """Words inside a region (strictly between its top and bottom)."""
    x0, top, x1, bottom = bbox
    return [w for w in page.extract_words(x_tolerance=x_tol)
            if w['top'] > top and w['bottom'] < bottom and w['x0'] >= x0 - 1 and w['x1'] <= x1 + 1]


def grid(page, bbox, x_tol):
    """Cells as (row, col, rowspan, colspan, bbox) for a borderless region; same shape as tables.grid."""
    x0, top, x1, bottom = bbox
    words = words_in(page, bbox, x_tol)
    lines = text_lines(words)
    # column splits
    lo, hi = int(x0), int(x1) + 1
    cover = [0] * (hi - lo + 1)
    for l in lines:
        seen = set()
        for w in l:
            for x in range(max(lo, int(w['x0'])), min(hi, int(w['x1']) + 1)):
                seen.add(x)
        for x in seen:
            cover[x - lo] += 1
    limit = SPAN_SHARE * len(lines)
    first_word = min(w['x0'] for w in words)
    last_word = max(w['x1'] for w in words)
    runs = []
    run = None
    for i, c in enumerate(cover + [limit + 1]):
        x = lo + i
        if c <= limit and first_word < x < last_word:
            run = run if run is not None else x
        else:
            if run is not None and x - run >= SPLIT_MIN:
                runs.append((run, x))
            run = None
    splits = []
    for a, b in runs:
        # split in the middle of the part no word covers, when there is one
        free = [lo + i for i in range(a - lo, b - lo) if cover[i] == 0]
        if len(free) < 3:  # covered all along: an indent under a wider line, not a column gap
            continue
        s = (free[0] + free[-1]) / 2
        # a column starts there: 2 or more lines have a word starting right of the run whose word before (if any)
        # ends left of the run
        starts = 0
        for l in lines:
            for k, w in enumerate(l):
                if a <= w['x0'] and (k == 0 or l[k - 1]['x1'] <= a + 1) and w['x0'] < b + COL_GAP:
                    starts += 1
                    break
        if starts >= 2:
            splits.append(s)
    # a column that holds only list marks (bullets, 'a.', '1)') is the mark column of a list, not a table column
    while True:
        col_x = [x0] + splits + [x1]
        drop = None
        for k in range(len(splits)):
            ws = [w for w in words if col_x[k] <= (w['x0'] + w['x1']) / 2 < col_x[k + 1]]
            if ws and all(LIST_MARK.match(w['text']) for w in ws):
                drop = k
                break
        if drop is None:
            break
        del splits[drop]
    ncols = len(col_x) - 1
    # rows
    inner = sorted(y for y, (a, b) in rules(page).items()
                   if top + 2 < y < bottom - 2 and b - a >= INNER_RULE_SHARE * (x1 - x0))
    if len(inner) >= 2:  # ruled rows (one inner rule alone is the rule under the header)
        row_y = [top] + inner + [bottom]
        bands = [(row_y[k], row_y[k + 1]) for k in range(len(row_y) - 1)]
        bands = [bd for bd in bands if any(bd[0] < (w['top'] + w['bottom']) / 2 < bd[1] for w in words)]
        row_lines = [[w for w in words if bd[0] < (w['top'] + w['bottom']) / 2 < bd[1]] for bd in bands]
    else:
        row_lines = []
        for l in lines:
            cells = {}
            for w in l:
                j = col_of(col_x, (w['x0'] + w['x1']) / 2)
                cells.setdefault(j, []).append(w)
            ruled = row_lines and any(max(w['bottom'] for w in row_lines[-1]) < y < l[0]['top'] for y in inner)
            if row_lines and not ruled and 0 not in cells and all(ws[0]['text'][:1].islower() for ws in cells.values()):
                prev = {col_of(col_x, (w['x0'] + w['x1']) / 2) for w in row_lines[-1]}
                if set(cells) <= prev:
                    row_lines[-1] += l
                    continue
            row_lines.append(list(l))
    tops = [min(w['top'] for w in r) for r in row_lines]
    bots = [max(w['bottom'] for w in r) for r in row_lines]
    row_y = [top] + [(bots[k] + tops[k + 1]) / 2 for k in range(len(row_lines) - 1)] + [bottom]
    if len(inner) >= 2:
        row_y = [top] + [max([top] + [y for y in inner if y <= tops[k + 1]]) for k in range(len(row_lines) - 1)] + [bottom]
    cells = []
    for i, r in enumerate(row_lines):
        spans = [[j, j] for j in range(ncols)]
        for w in r:
            a = col_of(col_x, w['x0'] + 0.5)
            b = col_of(col_x, w['x1'] - 0.5)
            if b > a:
                spans.append([a, b])
        # join overlapping spans into cells
        joined = []
        for a, b in sorted(spans):
            if joined and a <= joined[-1][1]:
                joined[-1][1] = max(joined[-1][1], b)
            else:
                joined.append([a, b])
        for a, b in joined:
            cells.append((i, a, 1, b - a + 1, (col_x[a], row_y[i], col_x[b + 1], row_y[i + 1])))
    return cells, len(row_lines), ncols


def col_of(col_x, x):
    for j in range(len(col_x) - 1):
        if x < col_x[j + 1]:
            return j
    return len(col_x) - 2
