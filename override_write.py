"""Override writer: turns reviewed proposals into the override graph of one protocol, in two halves.

    python3 override_write.py PID PROPOSAL_JSON REVIEW_CSV REVIEWER_IRI OUT_DIR ALIGNED_JSON [ALIGNED_JSON ...]

REVIEW_CSV has one row per override (column override) with decision accept / reject and an optional note;
rows with no decision are not written. Each ALIGNED_JSON (first alignment, then re-resolves) adds one binding per
target (element IRI at that producer commit). The review time is taken from REVIEW_CSV column reviewed_at when
present, else from the note text of the form ...YYYY-MM-DDTHH:MM:SSZ.

Writes OUT_DIR/{pid}_overrides.trig (graph {M}/overrides: overrides, targets with page + quote hash, bindings,
PROV; no protocol text) and OUT_DIR/{pid}_overrides_text.trig (graph {M}/overrides/text: exact quotes, band
labels, model reasons; keep it out of public repositories).
"""
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

from rdflib import BNode, Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, RDFS, XSD

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
OA = Namespace('http://www.w3.org/ns/oa#')
HERE = Path(__file__).resolve().parent

pid, prop_path, review_path, reviewer, out = (sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), URIRef(sys.argv[4]),
                                              Path(sys.argv[5]))
aligned = [json.loads(Path(a).read_text()) for a in sys.argv[6:]]
if not aligned:
    raise SystemExit('give at least one ALIGNED_JSON')
prop = json.loads(prop_path.read_text())
T = prop['transcription']
M = T.rsplit('/csp-text-v1', 1)[0]
EL = f'{M}/el/'  # element IRIs since the /el/ minter (2026-12-08)
for a in aligned:
    if a['transcription'] != T:
        raise SystemExit(f'{a["input_file"]} is for another transcription')
first = aligned[0]
if first['mode'] != 'first':
    raise SystemExit('the first ALIGNED_JSON must be the first alignment')
review = {r['override']: r for r in csv.DictReader(review_path.open()) if r['override'] and r['decision']}
writer_commit = subprocess.check_output(['git', '-C', str(HERE), 'rev-parse', 'HEAD'], text=True).strip()

ds = Dataset()
for p, ns in (('ct', CT), ('oa', OA), ('prov', PROV), ('dct', DCTERMS), ('rdfs', RDFS)):
    ds.bind(p, ns)
g = ds.graph(URIRef(f'{M}/overrides'))
tg = ds.graph(URIRef(f'{M}/overrides/text'))
file_iri = URIRef(M)
g.add((URIRef(f'{M}/overrides'), CT.writerCommit, Literal(writer_commit)))

# proposal activities, one per model request
agent = URIRef(f"{M}/overrides/agent/{prop['model']}")
g.add((agent, RDF.type, PROV.SoftwareAgent))
g.add((agent, RDFS.label, Literal(prop['model'])))
activity = {}
for sec in prop['sections']:
    a = URIRef(f"{M}/overrides/proposal/{sec['request_id']}")
    activity[sec['section_id']] = a
    g.add((a, RDF.type, PROV.Activity))
    g.add((a, RDF.type, CT.ToolProposal if 'tool_output_sha256' in prop else CT.AIProposal))
    g.add((a, PROV.wasAssociatedWith, agent))
    g.add((a, PROV.startedAtTime, Literal(prop['run_at'], datatype=XSD.dateTime)))
    g.add((a, PROV.used, URIRef(T)))
    g.add((a, PROV.used, URIRef(sec['section'])))
    g.add((a, CT.producerCommit, Literal(prop['producer_commit'])))
    if 'tool_output_sha256' in prop:  # a perception tool (e.g. Docling): its output file, no prompt
        g.add((a, CT.toolOutputSha256, Literal(prop['tool_output_sha256'])))
    else:
        g.add((a, CT.effort, Literal(prop['effort'])))
        g.add((a, CT.promptFile, Literal(prop['prompt_file'])))
        g.add((a, CT.promptSha256, Literal(prop['prompt_sha256'])))
    g.add((a, CT.proposerCommit, Literal(prop['proposer_commit'])))
    g.add((a, CT.requestId, Literal(sec['request_id'])))

# alignment activities, one per producer commit aligned against
align_act = {}
for a in aligned:
    act = URIRef(f"{M}/overrides/alignment/{a['producer_commit']}")
    align_act[a['producer_commit']] = act
    g.add((act, RDF.type, PROV.Activity))
    g.add((act, RDF.type, CT.Alignment))
    g.add((act, CT.producerCommit, Literal(a['producer_commit'])))
    g.add((act, PROV.used, URIRef(T)))

by_key = [{o['override']: o for o in a['overrides']} for a in aligned]
written = 0
for o in first['overrides']:
    r = review.get(o['override'])
    if r is None:
        continue
    status = {'accept': 'accepted', 'reject': 'rejected'}[r['decision']]
    ov = URIRef(f"{M}/overrides/{o['override']}")
    written += 1
    for cls in (CT.Override, OA.Annotation, PROV.Entity):
        g.add((ov, RDF.type, cls))
    g.add((ov, OA.motivatedBy, OA.editing))
    g.add((ov, CT.operation, CT[f"Op-{o['operation']}"]))
    g.add((ov, CT.reviewStatus, CT[f'ReviewStatus-{status}']))
    g.add((ov, PROV.wasGeneratedBy, activity[o['section_id']]))
    g.add((ov, CT.withinSection, URIRef(f"{EL}{o['section_id']}")))
    tg.add((ov, CT.bandLabel, Literal(o['band_label'])))
    if o.get('column_boundary') is not None:
        g.add((ov, CT.columnBoundary, Literal(o['column_boundary'], datatype=XSD.decimal)))
    tg.add((ov, CT.aiReason, Literal(o['reason'])))
    rv = URIRef(f'{ov}/review')
    g.add((ov, CT.review, rv))
    g.add((rv, RDF.type, PROV.Activity))
    g.add((rv, RDF.type, CT.Review))
    g.add((rv, PROV.used, ov))
    g.add((rv, PROV.wasAssociatedWith, reviewer))
    g.add((reviewer, RDF.type, PROV.Person))
    when = r.get('reviewed_at') or (re.search(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', r['note']) or [None])[0]
    if when:
        g.add((rv, PROV.endedAtTime, Literal(when, datatype=XSD.dateTime)))
    if r['note']:
        g.add((rv, RDFS.comment, Literal(r['note'])))
    for k, t in enumerate(o['targets'], start=1):
        ti = URIRef(f'{ov}/target/{k}')
        frag, qh = URIRef(f'{ti}/fragment'), URIRef(f'{ti}/quotehash')
        g.add((ov, OA.hasTarget, ti))
        g.add((ti, RDF.type, OA.SpecificResource))
        g.add((ti, CT.role, CT[f"Role-{t['role']}"]))
        g.add((ti, CT.expectedClass, CT[t['expected_class']]))
        g.add((ti, OA.hasSource, file_iri))
        g.add((ti, OA.hasSelector, frag))
        g.add((frag, RDF.type, OA.FragmentSelector))
        g.add((frag, DCTERMS.conformsTo, URIRef('http://tools.ietf.org/rfc/rfc3778')))
        g.add((frag, RDF.value, Literal(f"page={t['page']}")))
        g.add((frag, OA.refinedBy, qh))
        g.add((qh, RDF.type, CT.QuoteHashSelector))
        g.add((qh, CT.quoteSha256, Literal(t['quote_sha256'])))
        g.add((qh, CT.quoteLength, Literal(t['quote_length'], datatype=XSD.integer)))
        if t.get('occurrence') is not None:
            g.add((qh, CT.occurrence, Literal(t['occurrence'], datatype=XSD.integer)))
        tq = URIRef(f'{ti}/quote')
        tg.add((qh, OA.refinedBy, tq))
        tg.add((tq, RDF.type, OA.TextQuoteSelector))
        tg.add((tq, OA.exact, Literal(t['quote'])))
        for a, keyed in zip(aligned, by_key):
            at = keyed[o['override']]['targets'][k - 1]
            b = URIRef(f"{ti}/binding/{a['producer_commit']}")
            g.add((ti, CT.binding, b))
            g.add((b, CT.producerCommit, Literal(a['producer_commit'])))
            g.add((b, CT.alignment, CT[f"AlignmentOutcome-{at['alignment']}"]))
            g.add((b, PROV.wasGeneratedBy, align_act[a['producer_commit']]))
            if at.get('bound'):
                g.add((b, CT.element, URIRef(f"{EL}{at['bound']}")))
    for a, keyed in zip(aligned, by_key):
        st = URIRef(f"{M}/overrides/alignment/{a['producer_commit']}/{o['override']}")
        g.add((st, RDF.type, PROV.Entity))
        g.add((st, PROV.wasGeneratedBy, align_act[a['producer_commit']]))
        g.add((st, CT.overrideStatus, CT[f"AlignmentOutcome-{keyed[o['override']]['status']}"]))
        g.add((ov, CT.alignmentResult, st))

out.mkdir(parents=True, exist_ok=True)
for graph, name in ((g, 'overrides'), (tg, 'overrides_text')):
    one = Dataset()
    for p, ns in ds.namespaces():
        one.bind(p, ns)
    og = one.graph(graph.identifier)
    for t in graph:
        og.add(t)
    one.serialize(destination=out / f'{pid}_{name}.trig', format='trig')
print(pid, 'overrides written', written, 'of', len(first['overrides']), 'triples', len(g), '+', len(tg), 'text')
