"""Re-point an aspect graph through the IRI crosswalk to the element IRIs of a new build of the same file.

    python3 aspects_crosswalk.py CROSSWALK_TRIG NEW_BUILD_DIR PID ASPECT_TRIG OUT_DIR

Every element IRI ({file}/el/{id}) in the aspect graph that NEW_BUILD_DIR/{pid}_csp_structure.trig does not mint any
more is replaced by its successor in the crosswalk, when the crosswalk names exactly one: dct:isReplacedBy (same
element, start changed) or ct:mergedInto (the old text lies inside one larger new element). Fails on any retired
IRI without such a single successor (ct:splitInto, ct:retiredAs, or not in the crosswalk).
Quote check: for each subject with a re-pointed ct:foundIn (a quote or a detail item), every word of its ct:text
(letters and digits, lower case) must be printed in the elements it is found in after re-pointing, from
NEW_BUILD_DIR/{pid}_csp_text.trig; a word may carry one trailing footnote letter there ('haptoglobina'). A quote can
span several elements, so the words are looked up in all of them together. Fails otherwise.
Only element IRIs change. The graph gets one more generating activity ({graph}/crosswalk-repoint,
ct:IriRepointing) with the crosswalk and the new structure and text graphs (sha256) and this program's commit.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
EL = re.compile(r'^https://kerfors\.github\.io/soa-tables/id/sha256/[0-9a-f]{64}/el/[^/]+$')


def words(t):
    return re.findall(r'[0-9a-z]+', t.lower())


def main():
    cw_p, new_dir, pid, aspect, out_dir = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5])
    here = Path(__file__).resolve().parent
    if subprocess.check_output(['git', '-C', str(here), 'status', '--porcelain', '--untracked-files=no'],
                               text=True).strip():
        raise SystemExit('doc-transcript has uncommitted changes; commit first so ct:producerCommit names this code')
    code = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()

    structure_p = new_dir / f'{pid}_csp_structure.trig'
    text_p = new_dir / f'{pid}_csp_text.trig'
    new = Dataset(default_union=True)
    new.parse(structure_p, format='trig')
    new.parse(text_p, format='trig')
    minted = {s for s in new.subjects(RDF.type, None) if EL.match(str(s))}
    cw = Dataset(default_union=True)
    cw.parse(cw_p, format='trig')

    def successor(old):
        for pred in (DCTERMS.isReplacedBy, CT.mergedInto):
            targets = list(cw.objects(old, pred))
            if len(targets) == 1 and targets[0] in minted:
                return targets[0]
        return None

    def new_words(e):
        return set(words(str(new.value(e, CT.text) or new.value(e, CT.rawText) or new.value(e, DCTERMS.title) or '')))

    ds = Dataset()
    ds.parse(aspect, format='trig')
    graphs = [g for g in ds.graphs() if len(g)]
    if len(graphs) != 1:
        raise ValueError(f'{aspect}: expected one graph, got {[str(g.identifier) for g in graphs]}')
    g = graphs[0]
    gi = g.identifier

    m, no_successor = {}, []
    for t in set(g.all_nodes()):
        if isinstance(t, URIRef) and EL.match(str(t)) and t not in minted:
            s = successor(t)
            if s is None:
                no_successor.append(str(t).rsplit('/', 1)[1])
            else:
                m[t] = s
    if no_successor:
        raise ValueError(f'{pid}: retired element IRIs without a single successor: {sorted(no_successor)[:10]}')
    quote_fail, checked = [], 0
    for s in set(g.subjects(CT.foundIn, None)):
        found = list(g.objects(s, CT.foundIn))
        if not any(o in m for o in found) or g.value(s, CT.text) is None:
            continue
        checked += 1
        printed = set().union(*(new_words(m.get(o, o)) for o in found))
        missing = [w for w in words(str(g.value(s, CT.text)))
                   if w not in printed and not any(len(x) == len(w) + 1 and x.startswith(w) for x in printed)]
        if missing:
            quote_fail.append((str(s).rsplit('/', 3)[-3:], missing[:3]))
    if quote_fail:
        raise ValueError(f'{pid}: quote not inside the new element: {quote_fail[:10]}')

    out = Dataset()
    for p, ns in ds.namespaces():
        out.bind(p, ns)
    og = out.graph(gi)
    n = 0
    for s, p, o in g:
        og.add((m.get(s, s), p, m.get(o, o)))
        n += (s in m) + (o in m)
    act = URIRef(f'{gi}/crosswalk-repoint')
    og.add((gi, PROV.wasGeneratedBy, act))
    og.add((act, RDF.type, PROV.Activity))
    og.add((act, RDF.type, CT.IriRepointing))
    for name, path in (('crosswalk', cw_p), ('el_structure_new', structure_p), ('el_text_new', text_p)):
        inp = URIRef(f'{gi}/input/{name}')
        og.add((act, PROV.used, inp))
        og.add((inp, CT.sha256, Literal(hashlib.sha256(path.read_bytes()).hexdigest())))
    og.add((act, CT.producerCommit, Literal(code)))
    out_dir.mkdir(parents=True, exist_ok=True)
    out.serialize(destination=out_dir / aspect.name, format='trig')
    print(pid, 'retired IRIs', len(m), 'references re-pointed', n, 'quotes and items checked', checked)


if __name__ == '__main__':
    main()
