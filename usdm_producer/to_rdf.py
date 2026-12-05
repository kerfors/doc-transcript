"""USDM JSON -> RDF with usdm-rdf's JSON-LD context, kept as named graph {M}/usdm-v1 (TEST).

Same conversion as usdm-rdf notebook 60 (cell 4): the study object gets the context of
usdm_v4.context.jsonld and is parsed as JSON-LD with publicID = BASE_IRI. usdm-rdf is read only.
Checks: every subject under BASE_IRI; every provenance subject is a typed USDM instance in the graph.
"""
import json
import subprocess
import sys
from pathlib import Path

import rdflib
from rdflib import Dataset, URIRef
from rdflib.namespace import PROV, RDF

usdm_json, prov_trig, usdm_rdf_dir, base_iri, out_trig = sys.argv[1:6]
usdm_rdf_dir = Path(usdm_rdf_dir)
if not base_iri.endswith('/'):
    raise ValueError('BASE_IRI must end with /')

doc = json.loads(Path(usdm_json).read_text())
assert doc['usdmVersion'] == '4.0.0'
study = doc['study']
context = json.loads((usdm_rdf_dir / 'usdm_v4.context.jsonld').read_text())['@context']
study['@context'] = context
g = rdflib.Graph()
g.parse(data=json.dumps(study), format='json-ld', publicID=base_iri)

off = [s for s in set(g.subjects()) if isinstance(s, URIRef) and not str(s).startswith(base_iri)]
if off:
    raise ValueError(f'{len(off)} subjects outside BASE_IRI: {off[:3]}')

pg = Dataset()
pg.parse(prov_trig, format='trig')
prov_subjects = {s for s, _, _, _ in pg.quads((None, PROV.wasDerivedFrom, None, None))}
untyped = [s for s in prov_subjects if (s, RDF.type, None) not in g]
if untyped:
    raise ValueError(f'{len(untyped)} provenance subjects are not USDM instances: {sorted(untyped)[:5]}')

commit = subprocess.check_output(['git', '-C', str(usdm_rdf_dir), 'rev-parse', 'HEAD'], text=True).strip()
ds = Dataset()
ds.bind('usdm', rdflib.Namespace('https://w3id.org/cdisc/usdm/v4/'))
gn = ds.graph(URIRef(base_iri.rstrip('/')))
for t in g:
    gn.add(t)
ds.serialize(destination=out_trig, format='trig')
typed = {s for s in g.subjects(RDF.type, None)}
print(f'usdm-rdf commit {commit[:7]}; graph <{base_iri.rstrip("/")}>: {len(g)} triples, {len(typed)} typed instances')
print(f'provenance subjects: {len(prov_subjects)}, all typed USDM instances in the graph')
