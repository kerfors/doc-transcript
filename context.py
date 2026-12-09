"""Context graph and check C10: printed context links added to a built transcript, never changing it.

    python3 context.py STRUCTURE_TRIG PID OUT_DIR [CHECKS_JSON] [OVERRIDES_TRIG]

Reads the structure graph of one protocol ({pid}_csp_structure.trig of a build, or the published
{pid}_structure.trig) and writes OUT_DIR/{pid}_context.trig: one named graph {M}/csp-text-v1/context that only adds
layout links between elements the structure graph already has. Nothing is interpreted; each link says where an
element is printed, not what it means (step 1 of the context relation, Kerstin 2026-12-09):
- R1 ct:withinSection on the parts of a box (rows, columns, cells, cell groups and items, notes, caption): the
     section of the box. The structure graph states it on the box only; this gives every part its heading in one hop.
- R2 ct:listLead from a list to the paragraph printed directly before it (the ct:ListLead the structure graph
     already types; there the link is only implied by ct:position).
- R3 ct:columnHeader from a data cell (not printed empty, not in a header or band row) to each non-empty header cell
     printed above it in its column (column spans counted), taken from the nearest block of header rows above it in
     the same box. A header row repeated on a continuation page (ct:isRepeatedHeader) is skipped, so cells there
     point to the header block they continue under. No link when the box has no header row above the cell.
- R4 ct:columnGroup, in a borderless box (ct:borderless) only: from a data cell to the bold cell (ct:printedBold)
     printed nearest above it in its column, outside header rows; a bold cell is the group head for the columns it
     spans until the next bold cell there. No link when the cell's columns have different heads.
The links are found by code from the structure graph (extract first), and both ends are element IRIs of that graph
(resolve second). C10 fails when an end of a link is not an element of the structure graph, or when a ct:ListLead
has no list after it. With CHECKS_JSON ('-' for none), 'C10 context links resolve' is added to it.
With OVERRIDES_TRIG (the public half {pid}_overrides.trig), R3 also counts as header rows the rows of accepted
markHeaderRow overrides whose alignment at the structure graph's producer commit is aligned; the run records the
overrides file (sha256) it used.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
DOCO = Namespace('http://purl.org/spar/doco/')
BOXES = (CT.TableBox, CT.FigureBox)


def main():
    structure_p, pid, out_dir = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    checks_p = Path(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != '-' else None
    overrides_p = Path(sys.argv[5]) if len(sys.argv) > 5 else None
    here = Path(__file__).resolve().parent
    if subprocess.check_output(['git', '-C', str(here), 'status', '--porcelain', '--untracked-files=no'],
                               text=True).strip():
        raise SystemExit('doc-transcript has uncommitted changes; commit first so ct:producerCommit names this code')
    commit = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()

    src = Dataset()
    src.parse(structure_p, format='trig')
    graphs = [g for g in src.graphs() if len(g)]
    if len(graphs) != 1:
        raise ValueError(f'{structure_p}: expected one structure graph, got {[str(g.identifier) for g in graphs]}')
    sg = graphs[0]
    T = str(sg.identifier)
    if (URIRef(T), RDF.type, CT.Transcription) not in sg:
        raise ValueError(f'{structure_p}: graph {T} is not a ct:Transcription')
    base = T.rsplit('/', 1)[0] + '/el/'
    elements = {s for s in sg.subjects(RDF.type, None) if str(s).startswith(base)}

    ds = Dataset()
    for prefix, ns in (('ct', CT), ('prov', PROV), ('dct', DCTERMS)):
        ds.bind(prefix, ns)
    C = URIRef(f'{T}/context')
    g = ds.graph(C)

    # R1: parts of a box take the box's section
    parent = {s: o for s, o in sg.subject_objects(DCTERMS.isPartOf)}
    boxes = {s for b in BOXES for s in sg.subjects(RDF.type, b)}
    r1, box_no_section = 0, set()
    for e in sorted(elements):
        if e in boxes or sg.value(e, CT.withinSection) is not None:
            continue
        p = parent.get(e)
        while p is not None and p not in boxes:
            p = parent.get(p)
        if p is None:
            continue
        sec = sg.value(p, CT.withinSection)
        if sec is None:
            box_no_section.add(p)
            continue
        g.add((e, CT.withinSection, sec))
        r1 += 1

    # R2: list to the ct:ListLead printed directly before it (same parent, position one less)
    at = {}
    for s in elements:
        pos = sg.value(s, CT.position)
        if pos is not None and s in parent:
            at[(parent[s], int(pos))] = s
    lists = set(sg.subjects(RDF.type, CT.List))
    leads = set(sg.subjects(RDF.type, CT.ListLead))
    r2, lead_without_list = 0, []
    for lead in sorted(leads):
        nxt = at.get((parent.get(lead), int(sg.value(lead, CT.position)) + 1))
        if nxt not in lists:
            lead_without_list.append(str(lead)[len(base):])
            continue
        g.add((nxt, CT.listLead, lead))
        r2 += 1

    # R3: data cell to the header cells printed above it in its column, from the nearest block of header rows
    # above it in the same box (a header row repeated on a continuation page belongs to the block it repeats)
    def span(cell):
        first = int(sg.value(sg.value(cell, CT.inColumn), CT.position))
        return set(range(first, first + int(sg.value(cell, CT.colSpan) or 1)))

    # accepted markHeaderRow overrides aligned at this producer commit
    extra_header = set()
    if overrides_p is not None:
        OA = Namespace('http://www.w3.org/ns/oa#')
        od = Dataset(default_union=True)
        od.parse(overrides_p, format='trig')
        producer = str(sg.value(URIRef(T), CT.producerCommit))
        M = T.rsplit('/csp-text-v1', 1)[0]
        for ov in od.subjects(CT.operation, CT['Op-markHeaderRow']):
            st = od.value(URIRef(f'{M}/overrides/alignment/{producer}/{str(ov).rsplit("/", 1)[1]}'), CT.overrideStatus)
            if od.value(ov, CT.reviewStatus) != CT['ReviewStatus-accepted'] or st != CT['AlignmentOutcome-aligned']:
                continue
            for ti in od.objects(ov, OA.hasTarget):
                b = next(x for x in od.objects(ti, CT.binding) if str(od.value(x, CT.producerCommit)) == producer)
                extra_header.add(od.value(b, CT.element))

    rows_of = {}
    for r in sg.subjects(RDF.type, CT.TableRow):
        rows_of.setdefault(parent[r], []).append(r)
    cells_of = {}
    for c in sg.subjects(RDF.type, CT.TableCell):
        cells_of.setdefault(parent[c], []).append(c)
    r3, r3_cells = 0, 0
    for box, rows in rows_of.items():
        block, prev_header = [], False
        for r in sorted(rows, key=lambda x: int(sg.value(x, CT.position))):
            if sg.value(r, CT.isRepeatedHeader) is not None:
                continue
            if sg.value(r, CT.isHeader) is not None or r in extra_header:
                heads = [(c, span(c)) for c in cells_of.get(r, []) if sg.value(c, CT.printedEmpty) is None]
                block = block + heads if prev_header else heads
                prev_header = True
                continue
            prev_header = False
            if (r, RDF.type, CT.RowGroup) in sg:
                continue
            for c in cells_of.get(r, []):
                if sg.value(c, CT.printedEmpty) is not None:
                    continue
                cols = span(c)
                hs = [h for h, hcols in block if hcols & cols]
                for h in hs:
                    g.add((c, CT.columnHeader, h))
                r3 += len(hs)
                r3_cells += bool(hs)

    # R4: in a borderless box, a data cell to the group head printed bold above it in its column (a lab table's
    # 'Hepatic Hematology' over 'Hemoglobin'); the head holds for the columns it spans until the next bold cell there
    r4 = 0
    for box, rows in rows_of.items():
        if sg.value(box, CT.borderless) is None:
            continue
        head = {}
        for r in sorted(rows, key=lambda x: int(sg.value(x, CT.position))):
            if sg.value(r, CT.isHeader) is not None or sg.value(r, CT.isRepeatedHeader) is not None or r in extra_header:
                continue
            for c in sorted(cells_of.get(r, []), key=lambda x: min(span(x))):
                if sg.value(c, CT.printedEmpty) is not None:
                    continue
                cols = span(c)
                if sg.value(c, CT.printedBold) is not None:
                    for j in cols:
                        head[j] = c
                    continue
                hs = {head[j] for j in cols if j in head}
                if len(hs) == 1:
                    g.add((c, CT.columnGroup, hs.pop()))
                    r4 += 1

    # C10: every end of every link is an element of the structure graph
    unresolved = sorted({str(x)[len(base):] if str(x).startswith(base) else str(x)
                         for x in {x for s, p, o in g for x in (s, o)} | extra_header if x not in elements})
    ok = not unresolved and not lead_without_list

    run = URIRef(f'{C}/run')
    inp = URIRef(f'{C}/input/structure')
    g.add((C, RDF.type, CT.ContextGraph))
    g.add((C, RDF.type, PROV.Entity))
    g.add((C, PROV.wasDerivedFrom, URIRef(T)))
    g.add((C, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, PROV.used, inp))
    g.add((run, CT.producerCommit, Literal(commit)))
    g.add((inp, CT.sha256, Literal(hashlib.sha256(structure_p.read_bytes()).hexdigest())))
    if overrides_p is not None:
        oinp = URIRef(f'{C}/input/overrides')
        g.add((run, PROV.used, oinp))
        g.add((oinp, CT.sha256, Literal(hashlib.sha256(overrides_p.read_bytes()).hexdigest())))

    out_dir.mkdir(parents=True, exist_ok=True)
    ds.serialize(destination=out_dir / f'{pid}_context.trig', format='trig')
    detail = (f'R1 withinSection on box parts {r1} (boxes without section {len(box_no_section)}); '
              f'R2 listLead {r2} of {len(leads)} list leads; R3 columnHeader {r3} on {r3_cells} cells; R4 columnGroup {r4} '
              f'(header rows from overrides {len(extra_header)}); '
              f'unresolved {unresolved[:5]}; '
              f'list lead without list {lead_without_list[:5]}')
    if checks_p is not None:
        checks = json.loads(checks_p.read_text())
        checks['results']['C10 context links resolve'] = {'pass': ok, 'detail': detail}
        checks_p.write_text(json.dumps(checks, indent=1, ensure_ascii=False))
    print(pid, 'C10', 'pass' if ok else 'FAIL', detail)
    if not ok:
        sys.exit(1)


if __name__ == '__main__':
    main()
