"""Table breadth (TEST): transcript + table step + objectives/endpoints mapping on the protocols that transcribed
cleanly in the breadth run (C1 pass, >= 20 numbered headings, >= 90% heading/TOC agreement). Same code as for OA01
and Bayer: run.py, csp_transcribe.tables, usdm_producer/oe.map_objectives. Writes breadth_tables/{pid}/ and
breadth_tables/summary.csv (no protocol text)."""
import csv
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import openpyxl
from rdflib import Dataset

sys.path.insert(0, '/home/claude/csp/usdm_producer')
from oe import map_objectives  # noqa: E402

CSP = Path('/home/claude/csp'); STC = Path('/home/claude/stc'); DL = Path('/home/claude/dl')
OUT = CSP / 'breadth_tables'; OUT.mkdir(exist_ok=True)
CLEAN = [r['protocol'] for r in csv.DictReader(open(CSP / 'breadth' / 'summary.csv'))
         if r['C1'] == 'True' and int(r['numbered']) >= 20 and float(r['heading_toc_agree']) >= 0.9]
RULES = CSP / 'usdm_producer' / 'rules'
SECTION_ROLES = {r['printed_title']: r['role'] for r in csv.DictReader(open(RULES / 'section_roles.csv'))}
TABLE_COLUMNS = {r['printed_header']: r['role'] for r in csv.DictReader(open(RULES / 'table_columns.csv'))}
OE_LEVELS = list(csv.DictReader(open(RULES / 'objective_endpoint_levels.csv')))
wb = openpyxl.load_workbook('/home/claude/usdm-rdf/downloads/USDM_CT.xlsx', read_only=True, data_only=True)
vs = list(wb['DDF valid value sets'].iter_rows(values_only=True))
hdr = next(i for i, r in enumerate(vs) if r and r[0] == 'Project')
DDF = {}
for r in vs[hdr + 1:]:
    if r and r[3] and r[5]:
        DDF.setdefault(str(r[3]).strip(), {})[str(r[5]).strip()] = str(r[6]).strip()
PFX = ("PREFIX ct: <https://kerfors.github.io/csp-transcribe/id/terms/> PREFIX st: <https://kerfors.github.io/soa-tables/id/terms/> "
       "PREFIX dct: <http://purl.org/dc/terms/> PREFIX prov: <http://www.w3.org/ns/prov#>\n")
reg = {r['protocol_key']: r for r in csv.DictReader(open(STC / 'register.csv'))}

rows = []
for pid in CLEAN:
    pdf = DL / pid / ('Prot_000.pdf' if (DL / pid / 'Prot_000.pdf').exists() and pid in ('NCT04456686', 'NCT04304508')
                      else 'file_of_record.pdf')
    o = OUT / pid
    res = {'protocol': pid, 'collection': reg[pid]['collection']}
    p = subprocess.run([sys.executable, 'run.py', str(pdf), pid, str(STC), str(o)], cwd=CSP, capture_output=True, text=True)
    if p.returncode:
        res['error'] = 'transcript: ' + p.stderr.strip().splitlines()[-1][:200]; rows.append(res); continue
    sds = Dataset(); sds.parse(o / f'{pid}_csp_structure.trig', format='trig')
    soa_boxes = sorted({str(r.b).rsplit('/', 1)[1] for r in sds.query(PFX + "SELECT ?b WHERE { GRAPH ?g { ?b a ct:TableBox ; dct:hasPart ?t } }")})
    t = subprocess.run([sys.executable, '-m', 'csp_transcribe.tables', str(pdf), str(o), pid, ','.join(soa_boxes)],
                       cwd=CSP, capture_output=True, text=True)
    if t.returncode:
        res['error'] = 'tables: ' + t.stderr.strip().splitlines()[-1][:200]; rows.append(res); continue
    recs = json.loads((o / f'{pid}_tables.json').read_text())
    kinds = Counter(r['kind'] for r in recs)
    tables = [r for r in recs if r['kind'] == 'table']
    res.update({'boxes': len(recs), 'tables': kinds['table'], 'framed_text': kinds['framed text'],
                'no_text': kinds['no text in box']})
    for k in ('T1', 'T2', 'T3', 'T4'):
        res[f'{k}_pass'] = sum(1 for r in tables if [v for kk, v in r['checks'].items() if kk.startswith(k)][0][0])
    res['all_checks_pass'] = sum(1 for r in tables if all(v[0] for v in r['checks'].values()))
    res['bands'] = sum(1 for r in tables for x in r['rows'] if x['band'])
    res['cell_groups'] = sum(1 for r in tables for x in r['rows'] for c in x['cells'] if c.get('items') and any(g['label'] for g in c['items']['groups']))
    # objectives / endpoints with the producer's own function
    ds = Dataset()
    for f in (f'{pid}_csp_structure.trig', f'{pid}_csp_text.trig', f'{pid}_csp_tables.trig', f'{pid}_csp_tables_text.trig'):
        ds.parse(o / f, format='trig')
    log = []

    def q(s):
        return list(ds.query(PFX + s))

    def text_of(node):
        r = q(f"SELECT ?t WHERE {{ GRAPH ?g {{ <{node}> ct:text ?t }} }}")
        if len(r) != 1:
            raise ValueError(f'expected one text for {node}, got {len(r)}')
        return str(r[0].t)

    def local(iri):
        return str(iri).rsplit('/', 1)[1]

    n_code = [0]

    def code(c, decode, codelist=None):
        if DDF.get(codelist, {}).get(c) != decode:
            raise ValueError(f'{c} {decode} not in {codelist}')
        n_code[0] += 1
        return {'id': f'Code_{n_code[0]}', 'code': c, 'decode': decode}

    def record(uid, cls, attr, status, rule, sources=()):
        log.append({'usdm_id': uid or '', 'class': cls, 'attribute': attr, 'status': status, 'rule': rule})

    design = {}
    try:
        objs = map_objectives(q, text_of, local, code, record, pid, design,
                              [o / f'{pid}_csp_tables.trig'], SECTION_ROLES, TABLE_COLUMNS, OE_LEVELS)
    except Exception as e:
        res['error'] = 'objectives: ' + repr(e)[:200]; rows.append(res); continue
    oe_secs = q('SELECT ?s ?t WHERE { GRAPH ?g { ?s a ct:Section ; dct:title ?t ; dct:identifier ?n } }')
    res['oe_section'] = '; '.join(sorted({str(r.t) for r in oe_secs if SECTION_ROLES.get(str(r.t)) == 'objectives_endpoints'}))
    res['objectives'] = len(objs)
    res['endpoints'] = sum(len(x.get('endpoints', [])) for x in objs)
    res['objective_levels'] = dict(Counter(x['level']['decode'] for x in objs))
    res['endpoint_levels'] = dict(Counter(e['level']['decode'] for x in objs for e in x.get('endpoints', [])))
    res['oe_not_carried'] = '; '.join(sorted({r['rule'][:70] for r in log if r['status'] in ('not_carried', 'required_source_untranscribed')}))
    (o / f'{pid}_oe_log.json').write_text(json.dumps(log, indent=1))
    rows.append(res)
    print(pid, {k: res.get(k) for k in ('tables', 'framed_text', 'all_checks_pass', 'objectives', 'endpoints', 'oe_section', 'error')}, flush=True)

keys = []
for r in rows:
    for k in r:
        if k not in keys:
            keys.append(k)
with open(OUT / 'summary.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
print('DONE', len(rows))
