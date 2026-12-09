"""Emit the transcription as two named graphs.

- Structure graph {M}/csp-text-v1: DoCO/FaBiO/PROV/DCT types and containment, pages, headings, markers, the
  link from the SoA table box to the soa-tables SourceTable. No body text.
- Text graph {M}/csp-text-v1/text: the printed text of paragraphs, list items, notes; raw layout text of
  untranscribed tables and figures; running headers. Kept local.

File and Page IRIs are the soa-tables ones ({B}sha256/{hex}, {M}/page/{n}); own terms (ct:) live under
https://kerfors.github.io/doc-transcript/id/terms/ (D15), declared in schemas/rdf/doc-transcript-terms.ttl.
Every node has one ct: class; standard types come in addition. ListLead, RowGroup and FramedText are added
ct: types on a Paragraph, TableRow or TableBox; ImagePage is an added ct: type on a fabio:Page, linked by
ct:withinSection to the section it lies within when that section has text before and after it.
SoaTablesExtent is an added ct: type on a TableBox placed on image pages from the page range of the soa-tables
table it links to (the layout gives no box there).
"""
import json
import sys
from pathlib import Path

import re

from rdflib import BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

from .extract import join_lines


def norm_title(s):
    """Lower case, one space, no leading 'Table N' label, no trailing punctuation. None or empty gives None."""
    if not s:
        return None
    s = re.sub(r'\s+', ' ', s).strip().lower()
    s = re.sub(r'^table\s+[a-z]?\d+(\.\d+)*\s*[.:–—-]?\s*', '', s)
    s = s.strip(' .:;')
    return s or None


def title_fits(table_title, section_title, caption):
    """Table title equals, contains or is contained in the section title or the caption, after norm_title."""
    t = norm_title(table_title)
    if t is None:
        return False
    for x in (norm_title(section_title), norm_title(caption)):
        if x is not None and (x == t or x in t or t in x):
            return True
    return False


B = 'https://kerfors.github.io/soa-tables/id/'
CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
ST = Namespace(B + 'terms/')
FABIO = Namespace('http://purl.org/spar/fabio/')
OA = Namespace('http://www.w3.org/ns/oa#')
DOCO = Namespace('http://purl.org/spar/doco/')
PRODUCER = 'csp-text-v1'


def build_graphs(doc: dict, sha256: str, study_iri: str, soa: dict, producer_commit: str) -> Dataset:
    M = f'{B}sha256/{sha256}'
    T = f'{M}/{PRODUCER}'
    ds = Dataset()
    for prefix, ns in (('ct', CT), ('st', ST), ('fabio', FABIO), ('doco', DOCO), ('prov', PROV),
                       ('dct', DCTERMS), ('oa', OA)):
        ds.bind(prefix, ns)
    g = ds.graph(URIRef(T))
    tg = ds.graph(URIRef(f'{T}/text'))
    file_iri = URIRef(M)

    def el(local):
        return URIRef(f'{M}/el/{local}')

    def page(n):
        return URIRef(f'{M}/page/{n}')

    def typed(node, ct_class, *std):
        g.add((node, RDF.type, ct_class))
        for s in std:
            g.add((node, RDF.type, s))

    def pages_of(node_iri, pages):
        pages = sorted(set(pages))
        if len(pages) == 1:
            g.add((node_iri, CT.onPage, page(pages[0])))
        else:
            g.add((node_iri, CT.firstPage, page(pages[0])))
            g.add((node_iri, CT.lastPage, page(pages[-1])))

    # transcription, file, pages
    tr = URIRef(T)
    typed(tr, CT.Transcription, PROV.Entity)
    g.add((tr, PROV.hadPrimarySource, file_iri))
    g.add((tr, CT.aboutStudy, URIRef(study_iri)))
    g.add((tr, CT.refersToGraph, URIRef(soa['graph'])))
    g.add((tr, CT.refersToCollectionsCommit, Literal(soa['collections_commit'])))
    g.add((tr, CT.producerCommit, Literal(producer_commit)))
    g.add((tr, CT.textNormalization, CT.whitespaceCollapsed))
    g.add((file_iri, RDF.type, FABIO.DigitalManifestation))
    for p in doc['pages']:
        pi = page(p['page'])
        g.add((pi, RDF.type, FABIO.Page))
        g.add((pi, DCTERMS.isPartOf, file_iri))
        if p['image_only']:
            g.add((pi, RDF.type, CT.ImagePage))
        if p['printed_label']:
            g.add((pi, CT.pageLabel, Literal(p['printed_label'])))
        if p['header']:
            tg.add((pi, CT.runningHeader, Literal(p['header'])))

    def part(child, parent, position):
        g.add((child, DCTERMS.isPartOf, parent))
        g.add((child, CT.position, Literal(position, datatype=XSD.integer)))

    line_text = doc['line_text']

    def anchor(node_iri, lids):
        """One Web Annotation anchor per page, in the text graph: page fragment + the printed text on that page."""
        by_page = {}
        for lid in lids:
            by_page.setdefault(int(lid.split(':')[0]), []).append(re.sub(r'\s+', ' ', line_text[lid]).strip())
        for k, (pg, texts) in enumerate(sorted(by_page.items()), start=1):
            a = URIRef(f'{node_iri}/anchor/{k}')
            fs, tq = URIRef(f'{a}/fragment'), URIRef(f'{a}/quote')
            tg.add((node_iri, CT.anchor, a))
            tg.add((a, RDF.type, OA.SpecificResource))
            tg.add((a, OA.hasSource, file_iri))
            tg.add((a, OA.hasSelector, fs))
            tg.add((fs, RDF.type, OA.FragmentSelector))
            tg.add((fs, DCTERMS.conformsTo, URIRef('http://tools.ietf.org/rfc/rfc3778')))
            tg.add((fs, RDF.value, Literal(f'page={pg}')))
            tg.add((fs, OA.refinedBy, tq))
            tg.add((tq, RDF.type, OA.TextQuoteSelector))
            tg.add((tq, OA.exact, Literal(' '.join(texts))))

    if doc['cover']:
        c = el(doc['cover']['id'])
        typed(c, CT.CoverPage)
        part(c, file_iri, 0)
        g.add((c, CT.onPage, page(1)))
        tg.add((c, CT.rawText, Literal('\n'.join(doc['cover']['lines']))))
    front, body = el(doc['front_id']), el(doc['body_id'])
    typed(front, CT.FrontMatter, DOCO.FrontMatter)
    part(front, file_iri, 1)
    typed(body, CT.BodyMatter, DOCO.BodyMatter)
    part(body, file_iri, 2)

    soa_links = []
    sections = []

    def emit(children, parent_iri, section_title=None, section_iri=None):
        for pos, ch in enumerate(children, start=1):
            k = ch['kind']
            n = el(ch['id'])
            part(n, parent_iri, pos)
            if section_iri is not None:
                g.add((n, CT.withinSection, section_iri))
            if k in ('section', 'subsection'):
                std = [DOCO.Section]
                if (ch['title'] or '').strip().lower() == 'table of contents':
                    std.append(DOCO.TableOfContents)
                typed(n, CT.Section, *std)
                pages_of(n, [ch['first_page'], ch['last_page']])
                sections.append((ch['first_page'], ch['last_page'], n))
                g.add((n, DCTERMS.title, Literal(ch['title'])))
                if ch.get('label'):
                    g.add((n, DCTERMS.identifier, Literal(ch['label'])))
                anchor(n, ch['line_ids'])
                emit(ch['children'], n, ch['title'], n)
            elif k == 'paragraph':
                typed(n, CT.Paragraph, DOCO.Paragraph)
                nxt = children[pos] if pos < len(children) else None
                if nxt is not None and nxt['kind'] == 'list':
                    g.add((n, RDF.type, CT.ListLead))
                pages_of(n, ch['pages'])
                tg.add((n, CT.text, Literal(join_lines(ch['lines']))))
                anchor(n, ch['line_ids'])
            elif k == 'labelled':
                typed(n, CT.LabelledItem)
                pages_of(n, ch['pages'])
                g.add((n, CT.label, Literal(ch['label'])))
                tg.add((n, CT.text, Literal(join_lines(ch['lines']))))
                anchor(n, ch['line_ids'])
            elif k == 'list':
                std = [DOCO.List] + ([DOCO.BibliographicReferenceList] if ch['reference_list'] else [])
                typed(n, CT.List, *std)
                pages_of(n, [ch['first_page'], ch['last_page']])
                siblings = {}
                for it in ch['items']:
                    siblings.setdefault(it['parent_id'], []).append(it)
                for it in ch['items']:
                    if it.get('children'):
                        # paragraphs printed under the item take their place among its sub-items, in reading order
                        its = siblings.get(it['id'], []) + it['children']
                        siblings[it['id']] = sorted(its, key=lambda x: tuple(map(int, x['line_ids'][0].split(':'))))
                for parent_id, its in siblings.items():
                    container = n if parent_id is None else el(parent_id)
                    for ipos, it in enumerate(its, start=1):
                        ii = el(it['id'])
                        if it['kind'] == 'paragraph':
                            typed(ii, CT.Paragraph, DOCO.Paragraph)
                            part(ii, container, ipos)
                            if section_iri is not None:
                                g.add((ii, CT.withinSection, section_iri))
                            pages_of(ii, it['pages'])
                            tg.add((ii, CT.text, Literal(join_lines(it['lines']))))
                            anchor(ii, it['line_ids'])
                            continue
                        typed(ii, CT.ListItem)
                        part(ii, container, ipos)
                        if section_iri is not None:
                            g.add((ii, CT.withinSection, section_iri))
                        pages_of(ii, it['pages'])
                        if it['marker'] and it['marker'] != 'bullet':
                            g.add((ii, CT.marker, Literal(it['marker'])))
                        tg.add((ii, CT.text, Literal(join_lines(it['lines']))))
                        anchor(ii, it['line_ids'])
            elif k in ('table', 'figure'):
                if k == 'table':
                    typed(n, CT.TableBox, DOCO.TableBox)
                    pages_of(n, ch['pages'])
                    if ch['nested_redactions']:
                        g.add((n, CT.nestedRedactions, Literal(ch['nested_redactions'], datatype=XSD.integer)))
                    on_pages = [t for t in soa['tables']
                                if t['first_page'] <= min(ch['pages']) and max(ch['pages']) <= t['last_page']]
                    match = [t for t in on_pages if title_fits(t['title'], section_title, ch.get('caption'))]
                    if not match and len(on_pages) == 1:
                        match = on_pages
                    if len(match) > 1:
                        raise ValueError(f"{ch['id']}: more than one soa-tables table matches")
                    if match:
                        g.add((n, DCTERMS.hasPart, URIRef(match[0]['iri'])))
                        g.add((n, CT.transcriptStatus, CT['TranscriptStatus-soa_tables']))
                        soa_links.append((ch['id'], match[0]['iri']))
                    else:
                        g.add((n, CT.transcriptStatus, CT['TranscriptStatus-not_transcribed']))
                else:
                    typed(n, CT.FigureBox, DOCO.FigureBox)
                    pages_of(n, [ch['page']])
                    g.add((n, CT.transcriptStatus, CT['TranscriptStatus-not_transcribed']))
                tg.add((n, CT.rawText, Literal('\n'.join(ch['raw_lines']))))
                if ch.get('caption'):
                    ci = el(ch['caption_id'])
                    typed(ci, CT.BoxCaption)
                    part(ci, n, 0)
                    pages_of(ci, [ch['caption_page']])
                    g.add((ci, CT.text, Literal(ch['caption'])))
                    anchor(ci, ch.get('caption_lids', [ch['caption_lid']]))
                note_pages = ch.get('note_pages', [])
                for npos, (nid, note) in enumerate(zip(ch['note_ids'], ch['notes']), start=1):
                    ni = el(nid)
                    typed(ni, CT.BoxNote, DOCO.Footnote)
                    part(ni, n, npos)
                    if note_pages:
                        pages_of(ni, [note_pages[npos - 1]])
                        anchor(ni, ch['note_groups'][npos - 1])
                    tg.add((ni, CT.text, Literal(note)))
            elif k == 'redaction':
                typed(n, CT.Redaction)
                pages_of(n, [ch['page']])
                if ch.get('label'):
                    g.add((n, CT.redactionLabel, Literal(ch['label'])))
            elif k == 'toc_entry':
                typed(n, CT.TocEntry)
                pages_of(n, [ch['page']])
                if ch['label']:
                    g.add((n, CT.printedLabel, Literal(ch['label'])))
                g.add((n, CT.printedTitle, Literal(ch['title'])))
                g.add((n, CT.printedPageLabel, Literal(ch['printed_page'])))
                anchor(n, ch['line_ids'])
            else:
                raise ValueError(f'unknown kind {k}')

    emit(doc['front'], front)
    emit(doc['body'], body)
    for pos, ap in enumerate(doc['appended'], start=3):
        a = el(ap['id'])
        typed(a, CT.AppendedPage)
        part(a, file_iri, pos)
        g.add((a, CT.onPage, page(ap['page'])))
        emit(ap['children'], a)
    # an image page lies within the deepest section with text on an earlier and on a later page
    for p in doc['pages']:
        if p['image_only']:
            within = [n for f, l, n in sections if f < p['page'] < l]
            if within:
                g.add((page(p['page']), CT.withinSection, within[-1]))
    # image pages of a soa-tables table that no box covers: one box per run of such pages, placed from soa-tables
    image_pages = {p['page'] for p in doc['pages'] if p['image_only']}
    boxed = {t: set() for t in (x['iri'] for x in soa['tables'])}
    for t in soa['tables']:
        for s_ in g.subjects(DCTERMS.hasPart, URIRef(t['iri'])):
            pp = [g.value(s_, CT.onPage)] if g.value(s_, CT.onPage) else [g.value(s_, CT.firstPage), g.value(s_, CT.lastPage)]
            nums = [int(str(x).rsplit('/', 1)[1]) for x in pp]
            boxed[t['iri']].update(range(min(nums), max(nums) + 1))
    body_first = min((f for f, l, n in sections if str(n).startswith(str(el('s-')))), default=None)
    for t in sorted(soa['tables'], key=lambda x: (x['first_page'], x['iri'])):
        run = []
        for pg in range(t['first_page'], t['last_page'] + 2):
            if pg <= t['last_page'] and pg in image_pages and pg not in boxed[t['iri']]:
                run.append(pg)
                continue
            if run:
                n = el(f'img{run[0]}-{t["iri"].rsplit("/", 1)[1]}')
                typed(n, CT.TableBox, DOCO.TableBox)
                g.add((n, RDF.type, CT.SoaTablesExtent))
                within = [s for f, l, s in sections if f < run[0] and run[-1] < l]
                if within:
                    g.add((n, DCTERMS.isPartOf, within[-1]))
                    g.add((n, CT.withinSection, within[-1]))
                else:
                    g.add((n, DCTERMS.isPartOf, body if body_first is not None and run[0] >= body_first else front))
                pages_of(n, run)
                g.add((n, DCTERMS.hasPart, URIRef(t['iri'])))
                g.add((n, CT.transcriptStatus, CT['TranscriptStatus-soa_tables']))
                soa_links.append((str(n).rsplit('/', 1)[1], t['iri']))
                run = []
    return ds, soa_links


def soa_tables_info(trig_path: Path, collections_commit: str) -> dict:
    sg = Dataset()
    sg.parse(trig_path, format='trig')
    q = """PREFIX st: <%s> PREFIX dct: <http://purl.org/dc/terms/>
    SELECT ?g ?t ?title ?f ?l WHERE { GRAPH ?g { ?t a st:SourceTable ; st:firstPage ?f ; st:lastPage ?l .
    OPTIONAL { ?t dct:title ?title } } }""" % ST
    tables, graphs = [], set()
    for r in sg.query(q):
        graphs.add(str(r.g))
        tables.append({'iri': str(r.t), 'title': str(r.title) if r.title else None,
                       'first_page': int(str(r.f).rsplit('/', 1)[1]), 'last_page': int(str(r.l).rsplit('/', 1)[1])})
    if len(graphs) != 1:
        raise ValueError(f'expected one soa-tables graph, got {graphs}')
    return {'graph': graphs.pop(), 'tables': tables, 'collections_commit': collections_commit}


def write(ds: Dataset, out_base: Path):
    nq = ds.serialize(format='nquads')
    lines = sorted(l for l in nq.splitlines() if l.strip())
    Path(f'{out_base}.nq').write_text('\n'.join(lines) + '\n')
    ds.serialize(destination=f'{out_base}.trig', format='trig')
    return len(lines)
