import sys, re, subprocess, json, collections
import pdfplumber
sys.path.insert(0, '/home/claude/cidtest')
from decode import decode_char
PDF = '/home/claude/dl/NCT04323098/file_of_record.pdf'
first, last, tag = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
WORD = re.compile(r"[A-Za-z0-9]{3,}")
pdf = pdfplumber.open(PDF)
res = []
for n in range(first, last + 1):
    pg = pdf.pages[n - 1]
    unresolved = collections.Counter()
    chars = []
    for c in pg.chars:
        t = decode_char(c)
        if t is None:
            unresolved[c['fontname']] += 1
            continue
        if not c['upright'] and c['matrix'][1] > 0:
            # text runs bottom to top: rotate coordinates 90 degrees clockwise
            c = dict(c, x0=pg.height - c['bottom'], x1=pg.height - c['top'], top=c['x0'], bottom=c['x1'], upright=True)
        chars.append(dict(c, text=t))
    rotated = any(not c['upright'] for c in pg.chars)
    words = pdfplumber.utils.extract_words(chars, x_tolerance=1.5)
    layer = collections.Counter(w.lower() for x in words for w in WORD.findall(x['text']))
    png = f'/tmp/ocr_{n}'
    subprocess.run(['pdftoppm', '-r', '200', '-f', str(n), '-l', str(n), '-png', '-singlefile', PDF, png], check=True)
    if rotated:
        from PIL import Image
        Image.open(png + '.png').rotate(-90, expand=True).save(png + '.png')
    ocr = subprocess.run(['tesseract', png + '.png', '-', '--psm', '3'], capture_output=True, text=True).stdout
    o = collections.Counter(w.lower() for w in WORD.findall(ocr))
    common = sum((layer & o).values())
    res.append(dict(page=n, rotated=rotated, layer_words=sum(layer.values()), ocr_words=sum(o.values()), common=common,
                    unresolved=dict(unresolved),
                    only_layer=[w for w, k in (layer - o).most_common(8)],
                    only_ocr=[w for w, k in (o - layer).most_common(8)]))
json.dump(res, open(f'/home/claude/cidtest/verify_{tag}.json', 'w'), indent=1)
