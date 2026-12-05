"""Generate the terms page for https://kerfors.github.io/doc-transcript/id/terms/ from the terms file.

    python3 tools/terms_page.py

Reads schemas/rdf/doc-transcript-terms.ttl; writes docs/id/terms/index.html (one anchor per term) and a copy of
the terms file to docs/id/terms/doc-transcript-terms.ttl. The terms file is the single source; do not edit the
generated files.
"""
import html
import shutil
from pathlib import Path

from rdflib import Graph, Namespace
from rdflib.namespace import RDF, RDFS, SKOS

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'schemas' / 'rdf' / 'doc-transcript-terms.ttl'
OUT = ROOT / 'docs' / 'id' / 'terms'
CT = 'https://kerfors.github.io/doc-transcript/id/terms/'
PREFIXES = {
    CT: 'ct:',
    'http://purl.org/spar/doco/': 'doco:',
    'http://purl.org/spar/fabio/': 'fabio:',
    'http://www.w3.org/ns/prov#': 'prov:',
    'http://www.w3.org/ns/oa#': 'oa:',
    'http://www.w3.org/2001/XMLSchema#': 'xsd:',
}


def short(iri):
    s = str(iri)
    for base, p in PREFIXES.items():
        if s.startswith(base):
            local = s[len(base):]
            if base == CT:
                return f'<a href="#{html.escape(local)}">ct:{html.escape(local)}</a>'
            return f'<a href="{html.escape(s)}">{p}{html.escape(local)}</a>'
    return html.escape(s)


def local(iri):
    return str(iri)[len(CT):]


g = Graph().parse(SRC)
groups = [
    ('Classes', sorted(g.subjects(RDF.type, RDFS.Class), key=local)),
    ('Properties', sorted(g.subjects(RDF.type, RDF.Property), key=local)),
    ('Values', sorted(set(g.subjects(RDF.type, RDFS.Resource)) | set(g.subjects(RDF.type, SKOS.ConceptScheme))
                      | set(g.subjects(RDF.type, SKOS.Concept)), key=local)),
]
rows = []
for title, terms in groups:
    rows.append(f'<h2>{title}</h2>\n<table>\n<tr><th>Term</th><th>Label</th><th>Relation</th><th>Definition</th></tr>')
    for t in terms:
        if not str(t).startswith(CT):
            raise ValueError(f'term outside the namespace: {t}')
        rel = []
        for o in g.objects(t, RDFS.subClassOf):
            rel.append(f'subClassOf {short(o)}')
        for o in g.objects(t, RDFS.range):
            rel.append(f'range {short(o)}')
        for o in g.objects(t, SKOS.inScheme):
            rel.append(f'inScheme {short(o)}')
        label = g.value(t, RDFS.label) or g.value(t, SKOS.prefLabel)
        if label is None:
            raise ValueError(f'no label: {t}')
        comment = g.value(t, RDFS.comment) or ''
        rows.append(f'<tr id="{html.escape(local(t))}"><td><code>ct:{html.escape(local(t))}</code></td>'
                    f'<td>{html.escape(str(label))}</td><td>{"<br>".join(rel)}</td>'
                    f'<td>{html.escape(str(comment))}</td></tr>')
    rows.append('</table>')

page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>doc-transcript terms</title>
<link rel="alternate" type="text/turtle" href="doc-transcript-terms.ttl">
<style>
  body {{ font: 14px/1.45 system-ui, -apple-system, sans-serif; margin: 1.5em; color: #222; max-width: 1200px; }}
  table {{ border-collapse: collapse; font-size: 13px; }}
  td, th {{ border: 1px solid #ccc; padding: 3px 7px; text-align: left; vertical-align: top; }}
  th {{ background: #f0f0f0; }}
  tr:target {{ background: #fff6d5; }}
</style>
</head>
<body>
<h1>doc-transcript terms</h1>
<p><code>{CT}</code> (prefix <code>ct:</code>). Own terms of
<a href="https://github.com/kerfors/doc-transcript">doc-transcript</a> where FaBiO and DoCO have no term.
Turtle: <a href="doc-transcript-terms.ttl">doc-transcript-terms.ttl</a>. Generated from
<code>schemas/rdf/doc-transcript-terms.ttl</code> by <code>tools/terms_page.py</code>.</p>
<p>Instances carry their <code>ct:</code> class and the standard type directly (FaBiO, DoCO, PROV);
<code>rdfs:subClassOf</code> states that pairing. Table terms are provisional (D10).</p>
{chr(10).join(rows)}
</body>
</html>
"""
OUT.mkdir(parents=True, exist_ok=True)
(OUT / 'index.html').write_text(page)
shutil.copyfile(SRC, OUT / 'doc-transcript-terms.ttl')
print(f'{sum(len(t) for _, t in groups)} terms -> {OUT / "index.html"}')
