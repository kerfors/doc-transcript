import sys
from pathlib import Path
from rdflib import Dataset
ds = Dataset()
for f in sys.argv[2:]:
    ds.parse(f, format='trig')
for q in sorted(Path(sys.argv[1]).glob('*.rq')):
    res = list(ds.query(q.read_text()))
    print(f'== {q.name}: {len(res)} rows')
    for r in res[:40]:
        print('  ' + ' | '.join('' if v is None else str(v) for v in r))
