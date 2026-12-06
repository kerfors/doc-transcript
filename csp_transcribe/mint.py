"""Mint local ids from printed position. Code, never the model.

Rules (fail fast on any collision):
- Containers: 'cover', 'front', 'body', 'appended-p{page}'.
- Numbered section: 's-{label}' (printed label, e.g. s-5.1). A numbering that restarts inside a section (an embedded
  document, an appendix with its own numbering) is a scope: '{owner id}-n{label}' (e.g. s-16-n1, s-16-n1.1). Front-matter section without label: 'front-h{nn}'.
  Sub-heading section without label: '{parent}-h{nn}', nn = ordinal among sub-headings of that parent.
- Heading parts: '{section}-label', '{section}-title'.
- Blocks in a parent, one counter per kind: p (paragraph), l (list), t (table box), f (figure box),
  x (redaction), e (TOC entry). Width 3 for p and e, 2 otherwise.
- Labelled item ('Label: value'): counter k.
- List item: '{container}-m{marker}' from the printed marker ('[1000]' -> m1000, 'a.' -> ma, '4.1.1' -> m4.1.1,
  '[1a]' -> m1a, '8a.' -> m8a, 'I 01.' -> mI01); bullets and unmarked
  entries '{container}-i{nnn}'. The container is the list for top-level items and the parent item for sub-items
  (nesting from the printed indent: an item indented further than the item above it is part of that item; a labelled
  sub-criterion '8a.' / '[1a]' is part of the open item '8.' / '[1]' at any indent).
  Siblings with a repeated marker use ordinals (recorded).
- Paragraph inside a list item (indented note under the item): '{item}-p{nnn}'.
- Table or figure note: '{box}-n{nn}'.
"""
import re

KIND_PREFIX = {'paragraph': ('p', 3), 'labelled': ('k', 3), 'list': ('l', 2), 'table': ('t', 2), 'figure': ('f', 2),
               'redaction': ('x', 2), 'toc_entry': ('e', 3)}
SEGMENT = re.compile(r'^[A-Za-z0-9._-]+$')


class Minter:
    def __init__(self):
        self.seen = set()
        self.notes = []

    def take(self, local_id: str) -> str:
        if not SEGMENT.match(local_id):
            raise ValueError(f'bad local id {local_id!r}')
        if local_id in self.seen:
            raise ValueError(f'duplicate local id {local_id!r}')
        self.seen.add(local_id)
        return local_id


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
    counters = {}
    sub_count = 0
    for child in node.get('children', []):
        kind = child['kind']
        child_scope = scope
        if kind == 'section' and child.get('label'):
            if child.get('scope_start'):
                child_scope = parent_id
            child['id'] = minter.take(f"{child_scope}-n{child['label']}" if child.get('scoped') else f"s-{child['label']}")
        elif kind in ('section', 'subsection'):
            sub_count += 1
            child['id'] = minter.take(f'{parent_id}-h{sub_count:02d}')
        else:
            prefix, width = KIND_PREFIX[kind]
            counters[prefix] = counters.get(prefix, 0) + 1
            child['id'] = minter.take(f'{parent_id}-{prefix}{counters[prefix]:0{width}d}')
        if kind in ('section', 'subsection'):
            mint_children(child, child['id'], minter, child_scope if child.get('scoped') else None)
        elif kind == 'list':
            nest_items(child)
            mint_items(child['id'], [it for it in child['items'] if it['parent'] is None], child, minter)
            for it in child['items']:
                it['parent_id'] = it['parent']['id'] if it['parent'] is not None else None
                for k, para in enumerate(it.get('children', []), start=1):
                    para['id'] = minter.take(f"{it['id']}-p{k:03d}")
            for it in child['items']:
                del it['parent']
        elif kind in ('table', 'figure'):
            child['note_ids'] = [minter.take(f"{child['id']}-n{k:02d}") for k in range(1, len(child['notes']) + 1)]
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


def mint_items(container_id: str, siblings: list, lst: dict, minter: Minter):
    segs = [marker_segment(it['marker']) if it['marker'] and it['marker'] != 'bullet' else None for it in siblings]
    named = [x for x in segs if x is not None]
    use_markers = len(named) == len(set(named))
    if not use_markers:
        minter.notes.append(f'{container_id}: repeated marker among siblings, ordinals used')
    for k, (it, seg) in enumerate(zip(siblings, segs), start=1):
        it['id'] = minter.take(f'{container_id}-m{seg}' if use_markers and seg is not None
                               else f'{container_id}-i{k:03d}')
        mint_items(it['id'], [x for x in lst['items'] if x['parent'] is it], lst, minter)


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
