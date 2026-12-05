import sys, pdfplumber, collections
pdf = pdfplumber.open(sys.argv[1])
fonts = collections.Counter()
for i, p in enumerate(pdf.pages):
    lines = p.extract_text_lines(return_chars=True)
    for l in lines:
        c = l['chars'][0]
        fonts[(c['fontname'], round(c['size'], 1))] += 1
print(fonts.most_common(20))
for pn in [int(x) for x in sys.argv[2].split(',')]:
    p = pdf.pages[pn - 1]
    print(f'===== page {pn} size {p.width}x{p.height}')
    for l in p.extract_text_lines(return_chars=True):
        c = l['chars'][0]
        print(f"{l['top']:6.1f} {l['x0']:6.1f} {c['fontname'][-20:]:>20} {c['size']:4.1f} | {l['text'][:100]}")
