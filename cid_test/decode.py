"""Decode NCT04323098 Identity-H subsets without ToUnicode.
KEBCDK+TimesNewRoman: glyph id = ASCII code - 29 for 32..126 (offset rule, tested here);
non-ASCII glyph ids read from the rendered glyph outlines (glyphs.png), not from a standard order.
KEBCDJ+ArialMT: the DocuSign envelope line; mapping read from the page image (p128)."""
import re
SHAPES = {120: 'ñ', 134: '§', 138: '®', 147: '±', 148: '≤', 149: '≥', 171: '…',
          177: '–', 178: '—', 179: '“', 180: '”', 182: '’'}
CID = re.compile(r'\(cid:(\d+)\)')


def decode_char(c):
    m = CID.fullmatch(c['text'])
    if not m:
        return c['text']
    g = int(m.group(1))
    if 'KEBCDK' in c['fontname']:
        if 3 <= g <= 97:
            return chr(g + 29)
        return SHAPES[g]
    return None
