"""Minimal USDM v4 producer (TEST). Reads only the combined graph of one protocol file:
csp-text structure + text graphs and the soa-tables graph; template knowledge comes from rule tables
(usdm_producer/rules/*.csv, authored, to be reviewed) and per-protocol calls from decisions/{pid}.json.

Writes:
- {pid}_usdm.json        USDM 4.0.0 API JSON (contains protocol text: keep local)
- {pid}_mapping_log.csv  one row per USDM attribute set or left out: status, rule, source IRIs
- {pid}_usdm_prov.trig   graph {M}/usdm-v1/prov: <{M}/usdm-v1/{usdm id}> prov:wasDerivedFrom <transcript node>

Rules (REMAP-CAP Step 3 pattern):
- A value only where the transcript states it ('mapped') or where a stated rule computes it from printed values
  ('derived'). A required attribute with no source is left out and logged ('required_not_in_transcript'), or
  'required_source_untranscribed' when its source is a table box the transcript has not transcribed.
- Template knowledge by printed label or heading title, never by section number.
- Codes: DDF value sets checked against USDM_CT.xlsx (DDF-RA v4.0.0); other codes from verified tables.
- USDM ids are minted from transcript local ids; a rebuild gives identical output.
"""
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import openpyxl
from rdflib import Dataset, URIRef
from rdflib.namespace import PROV

HERE = Path(__file__).resolve().parent
CT = 'https://kerfors.github.io/doc-transcript/id/terms/'
ST = 'https://kerfors.github.io/soa-tables/id/terms/'
PFX = (f"PREFIX ct: <{CT}> PREFIX st: <{ST}> PREFIX dct: <http://purl.org/dc/terms/> "
       "PREFIX prov: <http://www.w3.org/ns/prov#>\n")

csp_structure, csp_text, soa_trig, ct_xlsx, out = (Path(a) for a in sys.argv[1:6])
pid = sys.argv[6]
table_graphs = [Path(a) for a in sys.argv[7:9]]  # optional: {pid}_csp_tables.trig, {pid}_csp_tables_text.trig
out.mkdir(parents=True, exist_ok=True)

ds = Dataset()
for f in (csp_structure, csp_text, soa_trig, *table_graphs):
    ds.parse(f, format='trig')


def q(sparql):
    return list(ds.query(PFX + sparql))


def read_csv(name):
    with open(HERE / 'rules' / name) as f:
        return list(csv.DictReader(f))


FIELD_RULES = {r['printed_label']: r['target'] for r in read_csv('title_page_fields.csv')}
SECTION_ROLES = {r['printed_title']: r['role'] for r in read_csv('section_roles.csv')}
PHASES = {r['printed_value']: (r['code'], r['decode'], r['verified']) for r in read_csv('phase_values.csv')}
DECISIONS = json.loads((HERE / 'decisions' / f'{pid}.json').read_text())
OE_LEVELS = read_csv('objective_endpoint_levels.csv')
TABLE_COLUMNS = {r['printed_header']: r['role'] for r in read_csv('table_columns.csv')}

# ---------------------------------------------------------------- codes
wb = openpyxl.load_workbook(ct_xlsx, read_only=True, data_only=True)
vs_rows = list(wb['DDF valid value sets'].iter_rows(values_only=True))
header = next(i for i, r in enumerate(vs_rows) if r and r[0] == 'Project')
DDF = {}
for r in vs_rows[header + 1:]:
    if r and r[3] and r[5]:
        DDF.setdefault(str(r[3]).strip(), {})[str(r[5]).strip()] = str(r[6]).strip()
VERIFIED = {
    'C25532': ('Inclusion Criteria', 'NCIt via BioPortal, looked up 2026-10-24 (early-clinical-design-research Step 3)'),
    'C25370': ('Exclusion Criteria', 'NCIt via BioPortal, looked up 2026-10-24 (early-clinical-design-research Step 3)'),
}
for _c, _d, _v in PHASES.values():
    VERIFIED[_c] = (_d, _v)
_code_n = 0


def code(c, decode, codelist=None):
    global _code_n
    _code_n += 1
    if codelist:
        if DDF.get(codelist, {}).get(c) != decode:
            raise ValueError(f'{c} {decode!r} not in DDF value set {codelist}')
        version = 'USDM_CT.xlsx DDF-RA v4.0.0'
    else:
        if VERIFIED[c][0] != decode:
            raise ValueError(f'{c} not verified as {decode!r}')
        version = VERIFIED[c][1]
    return {'id': f'Code_{_code_n}', 'code': c, 'codeSystem': 'http://www.cdisc.org',
            'codeSystemVersion': version, 'decode': decode, 'instanceType': 'Code'}


# ---------------------------------------------------------------- log and provenance
log = []
prov = {}


def record(usdm_id, cls, attr, status, rule, sources=()):
    sources = [str(s) for s in sources]
    log.append({'usdm_id': usdm_id or '', 'class': cls, 'attribute': attr, 'status': status, 'rule': rule,
                'sources': ' '.join(sources)})
    if usdm_id and status in ('mapped', 'derived'):
        prov.setdefault(usdm_id, set()).update(sources)


def local(iri):
    return str(iri).rsplit('/', 1)[1]


def text_of(node):
    r = q(f"SELECT ?t WHERE {{ GRAPH ?g {{ <{node}> ct:text ?t }} }}")
    if len(r) != 1:
        raise ValueError(f'expected one text for {node}, got {len(r)}')
    return str(r[0].t)


_order = {}


def doc_order(node):
    """Reading order: the chain of ct:position values from the file down to the node."""
    node = str(node)
    if node not in _order:
        r = q(f"SELECT ?parent ?pos WHERE {{ GRAPH ?g {{ <{node}> dct:isPartOf ?parent ; ct:position ?pos }} }}")
        _order[node] = (doc_order(r[0].parent) + (int(r[0].pos),)) if r else ()
    return _order[node]


# ---------------------------------------------------------------- transcript facts
tr = q("SELECT ?t ?file WHERE { GRAPH ?g { ?t a ct:Transcription ; prov:hadPrimarySource ?file } }")
assert len(tr) == 1
FILE = str(tr[0].file)
BASE = f'{FILE}/usdm-v1/'

# title page: LabelledItems (printed bold 'Label:' or a label line with its value), plain 'Label: value' paragraphs
# (a producer reading, logged), and label-line sections whose title is a field label (values = their paragraphs)
title_page = q('SELECT ?s WHERE { GRAPH ?g { ?s a ct:Section ; dct:title "Title Page" } }')
assert len(title_page) == 1
TP = title_page[0].s
fields = {}
for r in q(f"""SELECT ?x ?label WHERE {{ GRAPH ?g {{ ?x a ct:LabelledItem ; ct:label ?label ;
           ct:withinSection ?s . ?s dct:isPartOf* <{TP}> }} }}"""):
    if str(r.label) in FIELD_RULES:
        fields.setdefault(FIELD_RULES[str(r.label)], []).append((text_of(r.x), r.x, 'LabelledItem'))
for r in q(f"""SELECT ?p WHERE {{ GRAPH ?g {{ ?p a ct:Paragraph ; ct:withinSection ?s . ?s dct:isPartOf* <{TP}> }} }}"""):
    m = re.match(r'^([A-Z][A-Za-z ()/]{1,60}):\s*(.+)$', text_of(r.p))
    if m and m.group(1).strip() in FIELD_RULES:
        fields.setdefault(FIELD_RULES[m.group(1).strip()], []).append(
            (m.group(2).strip(), r.p, 'plain paragraph read as label: value (not printed bold)'))
for r in q(f"SELECT ?s ?title WHERE {{ GRAPH ?g {{ ?s a ct:Section ; dct:title ?title ; dct:isPartOf+ <{TP}> }} }}"):
    target = FIELD_RULES.get(str(r.title))
    if not target:
        continue
    for p in sorted(q(f"SELECT ?p WHERE {{ GRAPH ?g {{ ?p a ct:Paragraph ; dct:isPartOf <{r.s}> }} }}"),
                    key=lambda x: doc_order(x.p)):
        if re.match(r'^([A-Z][A-Za-z ()/]{1,60}):', text_of(p.p)):
            continue
        fields.setdefault(target, []).append((text_of(p.p), p.p, 'paragraph under a label-line heading'))
for target in fields:
    fields[target].sort(key=lambda v: doc_order(v[1]))


def field(target, required=True, single=True):
    v = fields.get(target, [])
    if single and len(v) > 1:
        raise ValueError(f'title page field {target!r}: {len(v)} values')
    if required and not v:
        raise ValueError(f'title page field {target!r} not found')
    return v[0] if (single and v) else (v or None)


def section_by_role(role):
    titles = [t for t, r in SECTION_ROLES.items() if r == role]
    found = q("SELECT ?s ?title WHERE { GRAPH ?g { ?s a ct:Section ; dct:title ?title } }")
    return [r.s for r in found if str(r.title) in titles]


def labelled_by_role(role):
    """A role heading printed as a label line with one value is a LabelledItem: same role, matched by its label."""
    titles = [t for t, r in SECTION_ROLES.items() if r == role]
    found = q("SELECT ?p ?label WHERE { GRAPH ?g { ?p a ct:LabelledItem ; ct:label ?label } }")
    return [r for r in found if str(r.label) in titles]


cover = q("SELECT ?c ?raw WHERE { GRAPH ?g { ?c a ct:CoverPage } GRAPH ?t { ?c ct:rawText ?raw } }")
assert len(cover) == 1
cover_iri, cover_raw = cover[0].c, str(cover[0].raw)
nct = sorted(set(re.findall(r'\bNCT\d{8}\b', cover_raw)))
assert len(nct) == 1

# ---------------------------------------------------------------- study, version, organizations, identifiers
pnum, pnum_src, _ = field('protocol_number')
study = {'id': 'Study_1', 'name': pnum, 'instanceType': 'Study'}
record('Study_1', 'Study', 'name', 'mapped', 'title page protocol number field', [pnum_src])

amend, amend_src, _ = field('amendment_number')
sv = {'id': 'StudyVersion_1', 'instanceType': 'StudyVersion'}
if amend.lower() != 'not applicable':
    sv['versionIdentifier'] = amend
    record('StudyVersion_1', 'StudyVersion', 'versionIdentifier', 'mapped', 'title page Amendment Number', [amend_src])
else:
    hdr = q("SELECT ?p ?h WHERE { GRAPH ?t { ?p ct:runningHeader ?h } }")
    versions = sorted({m.group(1) for r in hdr for m in [re.search(r'Version\s+(\S+)', str(r.h))] if m})
    if len(versions) != 1:
        raise ValueError(f'amendment not applicable and running header versions {versions}')
    sv['versionIdentifier'] = versions[0]
    record('StudyVersion_1', 'StudyVersion', 'versionIdentifier', 'derived',
           "Amendment Number 'not applicable'; version from the running header 'Version …' (same on every page)",
           [amend_src] + sorted({r.p for r in hdr}, key=str)[:1])
rat_secs = section_by_role('amendment_rationale')
rat = [p for s in rat_secs for p in q(f"SELECT ?p WHERE {{ GRAPH ?g {{ ?p a ct:Paragraph ; dct:isPartOf <{s}> }} }}")]
rat += labelled_by_role('amendment_rationale')
if rat:
    sv['rationale'] = '\n\n'.join(text_of(r.p) for r in sorted(rat, key=lambda x: doc_order(x.p)))
    record('StudyVersion_1', 'StudyVersion', 'rationale', 'mapped',
           'text under the amendment-rationale heading, or its labelled item (reading: amendment rationale = version rationale)',
           [r.p for r in rat])
else:
    record('StudyVersion_1', 'StudyVersion', 'rationale', 'required_not_in_transcript',
           'no amendment-rationale heading (original protocol) and no other version rationale printed')

orgs = [{'id': 'Organization_reg', 'name': 'ClinicalTrials.gov',
         'type': code('C93453', 'Clinical Study Registry', 'C188724'), 'instanceType': 'Organization'}]
record('Organization_reg', 'Organization', 'name', 'derived',
       'the file of record is the registry manifestation: cover page added by ClinicalTrials.gov (register source_url)',
       [cover_iri, FILE])
record('Organization_reg', 'Organization', 'type', 'derived', 'registry cover page -> Clinical Study Registry',
       [cover_iri])
for a in ('identifier', 'identifierScheme'):
    record('Organization_reg', 'Organization', a, 'required_not_in_transcript', 'no registry identifier printed')
identifiers = [{'id': 'StudyIdentifier_reg', 'text': nct[0], 'scopeId': 'Organization_reg',
                'instanceType': 'StudyIdentifier'}]
record('StudyIdentifier_reg', 'StudyIdentifier', 'text', 'mapped', 'NCT number on the registry cover page', [cover_iri])

sponsor = field('sponsor_name', required=False)
if sponsor:
    orgs.append({'id': 'Organization_sponsor', 'name': sponsor[0], 'instanceType': 'Organization'})
    record('Organization_sponsor', 'Organization', 'name', 'mapped', 'title page Sponsor Name', [sponsor[1]])
    for a in ('identifier', 'identifierScheme', 'type'):
        record('Organization_sponsor', 'Organization', a, 'required_not_in_transcript',
               'no sponsor identifier, scheme or organization type printed')
    identifiers.append({'id': 'StudyIdentifier_sponsor', 'text': pnum, 'scopeId': 'Organization_sponsor',
                        'instanceType': 'StudyIdentifier'})
    record('StudyIdentifier_sponsor', 'StudyIdentifier', 'text', 'mapped', 'protocol number, sponsor scope',
           [pnum_src, sponsor[1]])
    addr = field('sponsor_address', required=False)
    if addr:
        record('Organization_sponsor', 'Organization', 'legalAddress', 'not_expressible',
               'printed as one line; USDM Address needs structured parts and a country code; not split', [addr[1]])
else:
    both = field('sponsor_name_and_address', required=False, single=False) or []
    record(None, 'Organization', 'sponsor', 'not_expressible',
           'sponsor name and address printed together (one or more entities); not split by rule',
           [b[1] for b in both])
    record(None, 'StudyIdentifier', 'protocol number', 'required_not_in_transcript',
           'protocol number printed, but no sponsor organization to scope it', [pnum_src])
for v in field('regulatory_identifier', required=False, single=False) or []:
    record(None, 'StudyIdentifier', 'regulatory identifier', 'not_carried',
           f'{v[0]!r}: the issuing agency is not printed as an organization', [v[1]])
for v in field('master', required=False, single=False) or []:
    record(None, 'StudyVersion', 'master study', 'not_carried', 'describes the master study; one Study in this test',
           [v[1]])
for v in field('compound', required=False, single=False) or []:
    record(None, 'StudyIntervention', '-', 'not_carried', 'compound field; interventions are in untranscribed tables',
           [v[1]])
sv['studyIdentifiers'] = identifiers

titles = []
for target, ctype, decode in (('official_title', 'C207616', 'Official Study Title'),
                              ('brief_title', 'C207615', 'Brief Study Title'),
                              ('acronym', 'C94108', 'Study Acronym')):
    v = field(target, required=(target == 'official_title'))
    if v:
        tid = f'StudyTitle_{target}'
        titles.append({'id': tid, 'type': code(ctype, decode, 'C207419'), 'text': v[0], 'instanceType': 'StudyTitle'})
        record(tid, 'StudyTitle', 'text', 'mapped', f'title page field -> {decode} (rule table)', [v[1]])
sv['titles'] = titles

# document
first_block = sorted(q(f"""SELECT ?p ?c WHERE {{ GRAPH ?g {{ ?p dct:isPartOf <{TP}> ; a ?c .
                      FILTER(?c IN (ct:Paragraph, ct:LabelledItem)) }} }}"""), key=lambda x: doc_order(x.p))[0]
first_par = first_block.p
approval = field('approval_date', single=False) or []
stated = [x for x in approval if 'Approved' in x[0]]
dated = []
for v in approval:
    for fmt, pat in (('%d-%b-%Y', r'\d{2}-[A-Za-z]{3}-\d{4}'), ('%d %b %Y', r'\d{1,2} [A-Za-z]{3} \d{4}')):
        m = re.match(pat, v[0])
        if m:
            dated.append((datetime.strptime(m.group(0), fmt).date().isoformat(), v))
assert len(dated) == 1, dated
field_nodes = {str(v[1]) for vs in fields.values() for v in vs}
doc_name = pnum if (str(first_par) in field_nodes or str(first_block.c).endswith('LabelledItem')) else text_of(first_par)
sdd = {'id': 'StudyDefinitionDocument_1', 'name': doc_name, 'instanceType': 'StudyDefinitionDocument',
       'versions': [{'id': 'StudyDefinitionDocumentVersion_1', 'version': sv['versionIdentifier'],
                     'status': code('C25425', 'Approved', 'C188723'),
                     'dateValues': [{'id': 'GovernanceDate_1', 'name': 'Approval Date',
                                     'type': code('C71476', 'Approval Date', 'C207413'),
                                     'dateValue': dated[0][0], 'instanceType': 'GovernanceDate'}],
                     'instanceType': 'StudyDefinitionDocumentVersion'}]}
record('StudyDefinitionDocument_1', 'StudyDefinitionDocument', 'name', 'derived',
       'first title-page block when it is a plain paragraph (a heading line), else the protocol number',
       [first_par, pnum_src])
for a in ('type', 'templateName', 'language'):
    record('StudyDefinitionDocument_1', 'StudyDefinitionDocument', a, 'required_not_in_transcript', 'not printed')
record('StudyDefinitionDocumentVersion_1', 'StudyDefinitionDocumentVersion', 'version', 'derived',
       'same as StudyVersion.versionIdentifier', [amend_src])
if stated:
    record('StudyDefinitionDocumentVersion_1', 'StudyDefinitionDocumentVersion', 'status', 'mapped',
           "printed approval statement", [stated[0][1]])
else:
    record('StudyDefinitionDocumentVersion_1', 'StudyDefinitionDocumentVersion', 'status', 'derived',
           'reading: a printed approval date -> Approved', [dated[0][1][1]])
record('GovernanceDate_1', 'GovernanceDate', 'dateValue', 'derived', f'printed {dated[0][1][0]!r} as ISO 8601',
       [dated[0][1][1]])
record('GovernanceDate_1', 'GovernanceDate', 'geographicScopes', 'required_not_in_transcript', 'not printed')
study['documentedBy'] = [sdd]
sv['documentVersionIds'] = ['StudyDefinitionDocumentVersion_1']

# ---------------------------------------------------------------- design
design = {'id': 'InterventionalStudyDesign_1', 'name': f'{pnum} design', 'instanceType': 'InterventionalStudyDesign'}
off = field('official_title')
record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', 'name', 'derived',
       "label '<protocol number> design' (no design name printed)", [pnum_src])
record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', 'instanceType', 'derived',
       'reading: randomized, placebo-controlled trial in the official title -> interventional', [off[1]])
phase = field('phase')
if phase[0] not in PHASES:
    raise ValueError(f'printed phase {phase[0]!r} not in rules/phase_values.csv')
pc, pd_, _ = PHASES[phase[0]]
design['studyPhase'] = {'id': 'AliasCode_1', 'standardCode': code(pc, pd_), 'instanceType': 'AliasCode'}
record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', 'studyPhase', 'mapped',
       f'title page Study Phase {phase[0]!r} -> {pc} (rule table)', [phase[1]])
dr = [p for s in section_by_role('design_rationale')
      for p in q(f"SELECT ?p WHERE {{ GRAPH ?g {{ ?p a ct:Paragraph ; dct:isPartOf <{s}> }} }}")]
if dr:
    design['rationale'] = '\n\n'.join(text_of(r.p) for r in sorted(dr, key=lambda x: doc_order(x.p)))
    record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', 'rationale', 'mapped',
           "paragraphs under 'Scientific Rationale for Study Design' (by title)", [r.p for r in dr])
else:
    record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', 'rationale', 'required_not_in_transcript',
           'no design-rationale heading')
untranscribed = q("""SELECT ?b WHERE { GRAPH ?g { ?b a ct:TableBox ;
                  ct:transcriptStatus ct:TranscriptStatus-not_transcribed } }""")
record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', 'arms, studyCells', 'required_source_untranscribed',
       'intervention groups are in tables not yet transcribed (all untranscribed table boxes listed)',
       [r.b for r in untranscribed])
for a, why in (('population', 'includesHealthySubjects not printed as a field'),
               ('model', 'intervention model not mapped (not a title-page field in the rule table)')):
    record('InterventionalStudyDesign_1', 'InterventionalStudyDesign', a, 'required_not_in_transcript', why)

# objectives and endpoints from the transcribed table under the numbered 'Objectives and Endpoints' section
from oe import map_objectives  # noqa: E402
map_objectives(q, text_of, local, code, record, pnum, design, table_graphs, SECTION_ROLES, TABLE_COLUMNS, OE_LEVELS)

# eligibility: lists under the inclusion / exclusion headings; level-0 items are criteria, deeper items belong to them
items, criteria = [], []
for role, ccode, cdecode in (('inclusion', 'C25532', 'Inclusion Criteria'), ('exclusion', 'C25370', 'Exclusion Criteria')):
    secs = section_by_role(role)
    tops = []
    for sec in secs:
        tops += q(f"""SELECT ?item ?marker WHERE {{ GRAPH ?g {{ ?item a ct:ListItem ; dct:isPartOf ?list ;
                  ct:withinSection ?s . ?list a ct:List . ?s dct:isPartOf* <{sec}> .
                  OPTIONAL {{ ?item ct:marker ?marker }} }} }}""")
    for r in sorted(tops, key=lambda x: doc_order(x.item)):
        subs = q(f"SELECT ?sub WHERE {{ GRAPH ?g {{ ?sub a ct:ListItem ; dct:isPartOf+ <{r.item}> }} }}")
        parts = [r.item] + [x.sub for x in sorted(subs, key=lambda x: doc_order(x.sub))]
        criteria.append((role, ccode, cdecode, {'item': r.item, 'marker': str(r.marker) if r.marker else None,
                                                'parts': parts}))
crit_json = []
for role, ccode, cdecode, c in criteria:
    n = local(c['item'])
    marks = {str(r.i): str(r.m) for r in q("SELECT ?i ?m WHERE { GRAPH ?g { ?i a ct:ListItem ; ct:marker ?m } }")}
    text = '\n'.join(('' if p == c['item'] else '  ' + (marks[str(p)] + ' ' if str(p) in marks else '- ')) + text_of(p)
                      for p in c['parts'])
    ident = c['marker'] or ''
    items.append({'id': f'EligibilityCriterionItem_{n}', 'name': f'{pnum} {role} {ident}'.strip(), 'text': text,
                  'instanceType': 'EligibilityCriterionItem'})
    crit_json.append({'id': f'EligibilityCriterion_{n}', 'name': f'{pnum} {role} {ident}'.strip(),
                      'identifier': ident or n, 'category': code(ccode, cdecode),
                      'criterionItemId': f'EligibilityCriterionItem_{n}', 'instanceType': 'EligibilityCriterion'})
    record(f'EligibilityCriterionItem_{n}', 'EligibilityCriterionItem', 'text', 'mapped',
           'list item text with its sub-items (nested as printed)', c['parts'])
    record(f'EligibilityCriterion_{n}', 'EligibilityCriterion', 'identifier', 'mapped' if c['marker'] else 'derived',
           'printed marker' if c['marker'] else 'no marker printed: transcript local id', [c['item']])
    record(f'EligibilityCriterion_{n}', 'EligibilityCriterion', 'category', 'derived', f'list under the {role} heading',
           [c['item']])
for a, b in zip(crit_json, crit_json[1:]):
    a['nextId'], b['previousId'] = b['id'], a['id']
sv['eligibilityCriterionItems'] = items
design['eligibilityCriteria'] = crit_json

# ---------------------------------------------------------------- schedule: the main SoA table
boxes = q("""SELECT ?box ?t ?type WHERE { GRAPH ?g { ?box a ct:TableBox ; dct:hasPart ?t }
           GRAPH ?s { ?t st:tableType ?type } }""")
main = [r for r in boxes if str(r.type).endswith('TableType-main_soa')]
assert len(main) == 1, f'expected one main SoA table, got {len(main)}'
box_iri, table_iri = main[0].box, main[0].t
for r in boxes:
    if r is not main[0]:
        record(None, 'ScheduleTimeline', 'sub-timeline', 'not_carried',
               f'{local(r.type)} table: a second timeline needs anchoring decisions; not attempted', [r.box, r.t])
acts = q(f"""SELECT DISTINCT ?a ?name ?hdr ?parent WHERE {{ GRAPH ?g {{ ?a a st:UnifiedActivity ; st:name ?name ;
         prov:wasDerivedFrom ?row . ?row dct:isPartOf <{table_iri}> .
         OPTIONAL {{ ?a st:isSectionHeader ?hdr }} OPTIONAL {{ ?a st:parentName ?parent }} }} }}""")
acts.sort(key=lambda r: local(r.a))
activities = []
current_header = None
for r in acts:
    aid = f'Activity_{local(r.a)}'
    act = {'id': aid, 'name': str(r.name), 'instanceType': 'Activity'}
    activities.append(act)
    record(aid, 'Activity', 'name', 'mapped', 'printed activity name (soa-tables UnifiedActivity)', [r.a])
    parent = str(r.parent) if r.parent is not None else ''
    if r.hdr is not None and r.hdr.toPython() is True:
        current_header = (act, r.a)
        act['childIds'] = []
    elif parent:
        if current_header is None or current_header[0]['name'] != parent:
            raise ValueError(f'{local(r.a)}: printed parent {parent!r} is not the header above it')
        current_header[0]['childIds'].append(aid)
        record(current_header[0]['id'], 'Activity', 'childIds', 'derived',
               'soa-tables group header row and the rows naming it as parent', [current_header[1], r.a])
    else:
        current_header = None
for act in activities:
    if act.get('childIds') == []:
        raise ValueError(f"group header {act['name']!r} has no children")
for a, b in zip(activities, activities[1:]):
    a['nextId'], b['previousId'] = b['id'], a['id']

cols = q(f"""SELECT ?c ?ptype ?pname ?v ?pv WHERE {{ GRAPH ?g {{ ?c a st:UnifiedColumn ; st:propertyValue ?pv ;
          prov:wasDerivedFrom ?sc . ?sc dct:isPartOf <{table_iri}> .
          ?pv st:value ?v ; st:propertyRow ?prow . ?up a st:UnifiedProperty ; st:propertyType ?ptype ;
          st:propertyName ?pname ; prov:wasDerivedFrom ?prow }} }}""")
colvals = {}
for r in cols:
    colvals.setdefault(r.c, {})[local(r.ptype).split('-', 1)[1]] = (str(r.v), r.pv, str(r.pname))
if not colvals:
    raise ValueError('no column property values found')
order = sorted(colvals, key=lambda c: local(c))
out_of_seq = set(DECISIONS['out_of_sequence_visits']['value'])
epochs, encounters, sais = [], [], []
epoch_of = {}
for c in order:
    ev = colvals[c]
    e_name, e_src, _ = ev['epoch']
    if e_name not in epoch_of:
        k = len(epochs) + 1
        epoch_of[e_name] = f'StudyEpoch_{k}'
        epochs.append({'id': f'StudyEpoch_{k}', 'name': e_name, 'instanceType': 'StudyEpoch'})
        record(f'StudyEpoch_{k}', 'StudyEpoch', 'name', 'derived', 'distinct printed epoch header value, column order',
               [e_src])
        record(f'StudyEpoch_{k}', 'StudyEpoch', 'type', 'required_not_in_transcript',
               'needs a reading of the printed epoch name against the SDTM Epoch codelist; not done')
    v_name, v_src, _ = ev['visit']
    enc_id = f'Encounter_{local(c)}'
    encounters.append({'id': enc_id, 'name': v_name, 'type': code('C25716', 'Visit', 'C188728'),
                       'instanceType': 'Encounter'})
    record(enc_id, 'Encounter', 'name', 'mapped', 'printed visit header value', [v_src, c])
    record(enc_id, 'Encounter', 'type', 'derived', 'column under the visit header -> Visit', [v_src])
    for ptype, (val, src, pname) in ev.items():
        if ptype in ('epoch', 'visit') or not val:
            continue
        record(None, 'Timing / Encounter', ptype, 'not_carried',
               f'printed {pname!r} = {val!r}: no mapping in this minimal producer', [src])
    cells = q(f"""SELECT ?a ?m WHERE {{ GRAPH ?g {{ ?m a st:ConsolidatedCell ; st:column <{c}> ; st:activity ?a ;
              st:value ?v . FILTER(STRSTARTS(?v, "X")) }} }}""")
    other = q(f"""SELECT ?m ?v WHERE {{ GRAPH ?g {{ ?m a st:ConsolidatedCell ; st:column <{c}> ; st:value ?v .
              FILTER(!STRSTARTS(?v, "X")) }} }}""")
    for r in other:
        record(None, 'ScheduledActivityInstance', 'cell', 'not_carried',
               f'cell value {str(r.v)!r} is not an X mark; meaning not mapped', [r.m])
    sai_id = f'ScheduledActivityInstance_{local(c)}'
    sais.append({'id': sai_id, 'name': v_name, 'encounterId': enc_id, 'epochId': epoch_of[e_name],
                 'activityIds': sorted({f'Activity_{local(r.a)}' for r in cells}),
                 'instanceType': 'ScheduledActivityInstance'})
    record(sai_id, 'ScheduledActivityInstance', 'activityIds', 'mapped',
           "cells whose value starts with 'X' (footnote markers after X kept in soa-tables, not here)",
           [r.m for r in cells] + [c])
    record(sai_id, 'ScheduledActivityInstance', 'epochId', 'derived', "the column's printed epoch value", [e_src])
for a, b in zip(encounters, encounters[1:]):
    a['nextId'], b['previousId'] = b['id'], a['id']
in_sequence = [s for s in sais if s['name'] not in out_of_seq]
if len(in_sequence) != len(sais) - len(out_of_seq):
    raise ValueError(f'decision names visits not in the table: {out_of_seq}')
for a, b in zip(in_sequence, in_sequence[1:]):
    a['defaultConditionId'] = b['id']
in_sequence[-1]['timelineExitId'] = 'ScheduleTimelineExit_1'
record(None, 'ScheduledActivityInstance', 'defaultConditionId', 'derived',
       f"printed column order; out of sequence by decision: {sorted(out_of_seq)} "
       f"({DECISIONS['out_of_sequence_visits']['status']})", [box_iri])
timeline = {'id': 'ScheduleTimeline_1', 'name': f'{pnum} SoA', 'mainTimeline': True, 'entryId': in_sequence[0]['id'],
            'instances': sais, 'exits': [{'id': 'ScheduleTimelineExit_1', 'instanceType': 'ScheduleTimelineExit'}],
            'instanceType': 'ScheduleTimeline'}
record('ScheduleTimeline_1', 'ScheduleTimeline', 'instances', 'derived', 'one timeline from the main SoA table',
       [box_iri, table_iri])
record('ScheduleTimeline_1', 'ScheduleTimeline', 'entryCondition', 'required_not_in_transcript', 'not printed')
for r in q("SELECT ?n WHERE { GRAPH ?g { ?n a st:UnifiedAnnotation } }"):
    record(None, 'CommentAnnotation', '-', 'not_carried',
           'SoA footnote: cell-level notes have no USDM home; activity-level notes not attempted', [r.n])
design.update({'epochs': epochs, 'activities': activities, 'encounters': encounters, 'scheduleTimelines': [timeline]})

sv['studyDesigns'] = [design]
sv['organizations'] = orgs
study['versions'] = [sv]
doc = {'study': study, 'usdmVersion': '4.0.0', 'systemName': 'csp-transcribe test usdm_producer', 'systemVersion': '0'}
(out / f'{pid}_usdm.json').write_text(json.dumps(doc, indent=1, ensure_ascii=False))
with open(out / f'{pid}_mapping_log.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['usdm_id', 'class', 'attribute', 'status', 'rule', 'sources'])
    w.writeheader()
    w.writerows(log)
pds = Dataset()
pds.bind('prov', PROV)
g = pds.graph(URIRef(f'{BASE}prov'))
for uid, srcs in sorted(prov.items()):
    for s in sorted(srcs):
        g.add((URIRef(BASE + uid), PROV.wasDerivedFrom, URIRef(s)))
pds.serialize(destination=out / f'{pid}_usdm_prov.trig', format='trig')
print('USDM written; base', BASE)
print('log rows', len(log), {s: sum(1 for r in log if r['status'] == s) for s in sorted({r['status'] for r in log})})
print('prov links', sum(len(v) for v in prov.values()))
