"""Mint local ids from the printed start of each element (D1-D7, Kerstin 2026-12-08). Code, never the model.

An element is where its printed text starts: the page and the first words. Element IRIs are {file IRI}/el/{local id}
(rdf.py), independent of the producer. Rules (fail fast on any collision):
- Containers: 'cover', 'front', 'body', 'appended-p{page}'.
- Numbered section: 's-{label}' (printed label, e.g. s-5.1). A numbering that restarts inside a section (an embedded
  document, an appendix with its own numbering) is a scope: '{owner id}-n{label}' (e.g. s-16-n1, s-16-n1.1).
- Every other element: 'p{page}-{family}-{hash}', family omitted for text blocks:
  text blocks (paragraph, labelled item, list item, paragraph inside a list item, box note) 'p{page}-{hash}';
  unnumbered heading 'h', list 'list' (start of its first item), table box 'table', figure box 'fig', redaction
  'redaction', TOC entry 'toc'. page = page of the element's first printed line.
  hash = first 8 hex digits of sha256 over the first 48 characters of the normalised printed text (NFKD, lower
  case, letters and digits only); a printed marker counts as text ('4.1.1', 'a.', '[1000]'), a labelled item's
  label too. The same start in the same family on the same page: '-2', '-3' in reading order.
  No letters or digits: 'p{page}-{family}-{n}', ordinal on the page (text block family: 'block').
- Box caption: '{box}-cap'. Table rows, cells, columns: tables.py.
Containment and order are statements (dct:isPartOf, ct:position), not parts of the id.
"""
import hashlib
import re
import unicodedata

KIND_PREFIX = {'paragraph': ('p', 3), 'labelled': ('k', 3), 'list': ('l', 2), 'table': ('t', 2), 'figure': ('f', 2),
               'redaction': ('x', 2), 'toc_entry': ('e', 3)}
SEGMENT = re.compile(r'^[A-Za-z0-9._-]+$')


START_CHARS = 48


def normalise(text: str) -> str:
    """NFKD, lower case, letters and digits only (as the override quote hash)."""
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', text or '').lower())


class Minter:
    def __init__(self):
        self.seen = set()
        self.notes = []
        self.occurrences = {}

    def take(self, local_id: str) -> str:
        if not SEGMENT.match(local_id):
            raise ValueError(f'bad local id {local_id!r}')
        if local_id in self.seen:
            raise ValueError(f'duplicate local id {local_id!r}')
        self.seen.add(local_id)
        return local_id

    def start(self, page: int, family: str, text: str) -> str:
        """'p{page}-{family}-{hash}' from the printed start; family None for text blocks."""
        if not isinstance(page, int):
            raise ValueError(f'no page for {family or "text block"} {text[:40]!r}')
        norm = normalise(text)[:START_CHARS]
        if norm:
            base = f'p{page}-' + (f'{family}-' if family else '') + hashlib.sha256(norm.encode()).hexdigest()[:8]
            n = self.occurrences[base] = self.occurrences.get(base, 0) + 1
            return self.take(base if n == 1 else f'{base}-{n}')
        base = f'p{page}-{family or "block"}'
        n = self.occurrences[base] = self.occurrences.get(base, 0) + 1
        return self.take(f'{base}-{n}')


def first_page(node: dict) -> int:
    """Page of the node's first printed line."""
    if node.get('line_ids'):
        return int(node['line_ids'][0].split(':')[0])
    if node.get('pages'):
        return node['pages'][0]
    return node.get('first_page') or node.get('page')


def item_text(it: dict) -> str:
    marker = it['marker'] + ' ' if it.get('marker') and it['marker'] != 'bullet' else ''
    return marker + ' '.join(it['lines'])


def marker_segment(marker: str):
    m = re.fullmatch(r'\[(\d+[a-z]?|[A-Za-z]|[ivx]+)\]', marker)
    if m:
        return m.group(1)
    m = re.fullmatch(r'([IE]) ?(\d{2})\.', marker)
    if m:
        return m.group(1) + m.group(2)
    m = re.fullmatch(r'\(?([A-Za-z0-9]+)[.)]', marker)
    if m:
        return m.group(1)
    if re.fullmatch(r'\d+(?:\.\d+)+', marker):
        return marker
    return None


def mint_children(node: dict, parent_id: str, minter: Minter, scope: str = None):
    for child in node.get('children', []):
        kind = child['kind']
        child_scope = scope
        if kind == 'section' and child.get('label'):
            if child.get('scope_start'):
                child_scope = parent_id
            child['id'] = minter.take(f"{child_scope}-n{child['label']}" if child.get('scoped') else f"s-{child['label']}")
        elif kind in ('section', 'subsection'):
            child['id'] = minter.start(first_page(child), 'h', ((child.get('label') or '') + ' ' + (child['title'] or '')))
        elif kind in ('paragraph', 'labelled'):
            text = ' '.join(child['lines'])
            child['id'] = minter.start(first_page(child), None, (child['label'] + ' ' + text) if kind == 'labelled' else text)
        elif kind == 'list':
            child['id'] = minter.start(first_page(child['items'][0]), 'list', item_text(child['items'][0]))
        elif kind == 'table':
            child['id'] = minter.start(first_page(child), 'table', ' '.join(child['raw_lines']))
        elif kind == 'figure':
            child['id'] = minter.start(child['page'], 'fig', ' '.join(child['raw_lines']))
        elif kind == 'redaction':
            child['id'] = minter.start(child['page'], 'redaction', (child.get('label') or '') + ' ' + ' '.join(child['raw_lines']))
        elif kind == 'toc_entry':
            child['id'] = minter.start(child['page'], 'toc', (child['label'] or '') + ' ' + child['title'])
        else:
            raise ValueError(f'unknown kind {kind}')
        if kind in ('section', 'subsection'):
            mint_children(child, child['id'], minter, child_scope if child.get('scoped') else None)
        elif kind == 'list':
            nest_items(child)
            mint_items(child, minter)
            for it in child['items']:
                it['parent_id'] = it['parent']['id'] if it['parent'] is not None else None
            for it in child['items']:
                del it['parent']
        elif kind in ('table', 'figure'):
            note_pages = child.get('note_pages') or [first_page(child)] * len(child['notes'])
            child['note_ids'] = [minter.start(pg, None, note) for pg, note in zip(note_pages, child['notes'])]
            if child.get('caption'):
                child['caption_id'] = minter.take(f"{child['id']}-cap")


LETTERED = re.compile(r'(\[?)(\d+)[a-z]([.)\]])')


def nest_items(lst: dict):
    """Parent of each item: the nearest item above it with a smaller printed indent (3 pt tolerance). A labelled
    sub-criterion ('8a.', '[1a]') is part of the open item with its number in the same form ('8.', '[1]') at any
    indent."""
    stack = []
    for it in lst['items']:
        m = LETTERED.fullmatch(it['marker'] or '')
        base = m.group(1) + m.group(2) + m.group(3) if m else None
        if base is not None and any(s['marker'] == base for s in stack):
            while stack[-1]['marker'] != base:
                stack.pop()
        else:
            while stack and it['x0'] <= stack[-1]['x0'] + 3:
                stack.pop()
        it['parent'] = stack[-1] if stack else None
        stack.append(it)


def mint_items(lst: dict, minter: Minter):
    """Items and the paragraphs printed under them, in reading order (list order, each item's paragraphs after it)."""
    for it in lst['items']:
        it['id'] = minter.start(first_page(it), None, item_text(it))
        for para in it.get('children', []):
            para['id'] = minter.start(first_page(para), None, ' '.join(para['lines']))


def mint(doc: dict) -> Minter:
    minter = Minter()
    if doc['cover']:
        doc['cover']['id'] = minter.take('cover')
    front = {'children': doc['front']}
    doc['front_id'] = minter.take('front')
    mint_children(front, 'front', minter)
    doc['body_id'] = minter.take('body')
    mint_children({'children': doc['body']}, 'body', minter)
    for page_node in doc['appended']:
        page_node['id'] = minter.take(f"appended-p{page_node['page']}")
        mint_children(page_node, page_node['id'], minter)
    return minter
