import json,sys
d=json.load(open(sys.argv[1]))
def show(n,ind=0):
    k=n['kind']
    if k in('section','subsection'):
        print('  '*ind+f"[{k}] {n.get('label') or '-'} {n['title'][:60]}  p{n['first_page']}-{n['last_page']}")
        for c in n['children']: show(c,ind+1)
    elif k=='list':
        print('  '*ind+f"[list{' refs' if n['reference_list'] else ''}] {len(n['items'])} items p{n['first_page']}-{n['last_page']} markers={[i['marker'] for i in n['items']][:6]}")
    elif k=='paragraph':
        print('  '*ind+f"[para] p{n['pages']} {(' '.join(n['lines']))[:70]}")
    elif k=='table':
        print('  '*ind+f"[table] p{n['pages']} lines={len(n['raw_lines'])} notes={len(n['notes'])} redact={n['nested_redactions']}")
    elif k=='toc_entry': pass
    else:
        print('  '*ind+f"[{k}] p{n.get('page')} {n.get('raw_lines',[''])[:1]}")
print('cover',d['cover'] and d['cover']['family'])
for n in d['front']:show(n)
print('--- body')
for n in d['body']:show(n)
print('review',d['review'])
toc=[c for s in d['front'] if s['title']=='Table of Contents' for c in s['children'] if c['kind']=='toc_entry']
print('toc entries',len(toc), toc[:2], toc[-2:])
