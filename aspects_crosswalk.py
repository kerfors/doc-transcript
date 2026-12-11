"""Re-point an aspect graph through the IRI crosswalk to the element IRIs of a new build of the same file.

    python3 aspects_crosswalk.py CROSSWALK_TRIG NEW_BUILD_DIR PID ASPECT_TRIG OUT_DIR

Every element IRI ({file}/el/{id}) in the aspect graph that NEW_BUILD_DIR/{pid}_csp_structure.trig does not mint any
more is followed through the crosswalk: dct:isReplacedBy or ct:mergedInto with exactly one successor, or
ct:splitInto with its parts.
- ct:foundIn of a subject with ct:text (a quote or a detail item): the retired elements are replaced by the fewest
  new elements, among the successors and their parts (dct:isPartOf, any depth), that print every word of the text
  that the subject's other, still minted elements do not print: first the shortest single element that prints all
  of them, else elements added one at a time, each the one printing most of the words still missing (a quote that
  lay in one flowed paragraph can now lie in one cell of a table). Words: letters and digits, lower case, from
  NEW_BUILD_DIR/{pid}_csp_text.trig; a word may carry one trailing footnote letter there ('haptoglobina').
- any other use of a retired IRI: its single successor.
Fails on a retired IRI it cannot place this way (ct:retiredAs, not in the crosswalk, or words no element set prints).
Only element IRIs change. The graph gets one more generating activity (ct:IriRepointing) with the crosswalk and the
new structure and text graphs (sha256) and this program's commit: {graph}/crosswalk-repoint/{step}, step = the first
12 hex of the new structure's producer commit, its inputs under it, so each re-point step keeps its own PROV.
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

    def text_of(e):
        return str(new.value(e, CT.text) or new.value(e, CT.rawText) or new.value(e, DCTERMS.title) or '')

    def new_words(e):
        ws = words(text_of(e))
        # a sub- or superscript can be its own word in the cell text ('B' '12' for 'B12')
        return set(ws) | {a + b for a, b in zip(ws, ws[1:])}

    def page_of(e):
        while e is not None:
            pg = new.value(e, CT.onPage)
            if pg is not None:
                return pg
            e = new.value(e, DCTERMS.isPartOf)
        return None

    def section_of(e):
        while e is not None:
            if (e, RDF.type, CT.Section) in new:
                return e
            w = new.value(e, CT.withinSection)
            if w is not None:
                return w
            e = new.value(e, DCTERMS.isPartOf)
        return None

    by_page = {}
    for e in minted:
        by_page.setdefault(page_of(e), []).append(e)

    kids = {}
    for c, par in new.subject_objects(DCTERMS.isPartOf):
        if c in minted:
            kids.setdefault(par, []).append(c)

    def below(e):
        out, todo = [], [e]
        while todo:
            x = todo.pop()
            out.append(x)
            todo += kids.get(x, [])
        return out

    def successors(old):
        one = successor(old)
        if one is not None:
            return [one]
        return [t for t in cw.objects(old, CT.splitInto) if t in minted]

    def has(printed, w):
        return w in printed or any(len(x) == len(w) + 1 and x.startswith(w) for x in printed)

    ds = Dataset()
    ds.parse(aspect, format='trig')
    graphs = [g for g in ds.graphs() if len(g)]
    if len(graphs) != 1:
        raise ValueError(f'{aspect}: expected one graph, got {[str(g.identifier) for g in graphs]}')
    g = graphs[0]
    gi = g.identifier

    # ct:foundIn of quotes and items: per subject, by the words of its text
    found_new, unplaced, checked = {}, [], 0
    for s in set(g.subjects(CT.foundIn, None)):
        found = list(g.objects(s, CT.foundIn))
        gone = [o for o in found if EL.match(str(o)) and o not in minted]
        if not gone or g.value(s, CT.text) is None:
            continue
        checked += 1
        kept = [o for o in found if o not in gone]
        printed = set().union(set(), *(new_words(o) for o in kept))
        need = [w for w in dict.fromkeys(words(str(g.value(s, CT.text)))) if not has(printed, w)]
        if not need:  # the other elements print it all: place it by all its words all the same
            need = list(dict.fromkeys(words(str(g.value(s, CT.text)))))
        cand = list(dict.fromkeys(e for o in gone for t in successors(o) for e in below(t)))
        # when the successors do not print every word: any element on the page the retired element was on
        old_pages = {page_of(t) for o in gone for t in successors(o)} - {None}
        if not all(any(has(new_words(e), w) for e in cand) for w in need):
            cand += [e for pg in sorted(old_pages) for e in sorted(by_page.get(pg, [])) if e not in cand]
        cw_words = {e: new_words(e) for e in cand}
        whole = [e for e in cand if all(has(cw_words[e], w) for w in need)]
        if whole:
            chosen = [min(whole, key=lambda e: (len(text_of(e)), str(e)))]
        else:
            chosen, left = [], list(need)
            while left:
                best = max(cand, key=lambda e: (sum(has(cw_words[e], w) for w in left), -len(text_of(e)), str(e)), default=None)
                if best is None or not any(has(cw_words[best], w) for w in left):
                    break
                chosen.append(best)
                left = [w for w in left if not has(cw_words[best], w)]
            if left:
                unplaced.append((str(s).rsplit('/', 3)[-3:], left[:3]))
                continue
        found_new[s] = (gone, chosen)
    if unplaced:
        raise ValueError(f'{pid}: words of a quote or item not printed in the successors: {unplaced[:10]}')

    # any other use of a retired IRI: its single successor
    m, no_successor = {}, set()
    for s2, p2, o2 in g:
        placed = p2 == CT.foundIn and s2 in found_new and o2 in found_new[s2][0]
        for t in ((s2,) if placed else (s2, o2)):
            if isinstance(t, URIRef) and EL.match(str(t)) and t not in minted and t not in m:
                if p2 == CT.inSection and t == o2:
                    # a section: the section the successors are printed in
                    succ = successors(t)
                    pm = re.match(r'p(\d+)-', str(t).rsplit('/el/', 1)[1])  # page in the retired IRI ('p81-h-...')
                    page = URIRef(str(t).rsplit('/el/', 1)[0] + f'/page/{pm.group(1)}') if pm else None
                    same = [x for x in succ if page is not None and page_of(x) == page]
                    secs = {section_of(x) for x in (same or succ)} - {None}
                    if len(secs) > 1:  # one of them is a section itself: the elements below are in it
                        secs = {x for x in secs if x in succ} or secs
                    if len(secs) == 1:
                        m[t] = secs.pop()
                        continue
                one = successor(t)
                if one is None:
                    no_successor.add(str(t).rsplit('/', 1)[1])
                else:
                    m[t] = one
    if no_successor:
        raise ValueError(f'{pid}: retired element IRIs without a single successor: {sorted(no_successor)[:10]}')

    out = Dataset()
    for p, ns in ds.namespaces():
        out.bind(p, ns)
    og = out.graph(gi)
    n = 0
    for s, p, o in g:
        if p == CT.foundIn and s in found_new and o in found_new[s][0]:
            continue
        og.add((m.get(s, s), p, m.get(o, o)))
        n += (s in m) + (o in m)
    for s, (gone, chosen) in found_new.items():
        for e in chosen:
            og.add((m.get(s, s), CT.foundIn, e))
        n += len(gone)
    commits = {str(o) for o in new.objects(None, CT.producerCommit)}
    if len(commits) != 1:
        raise SystemExit(f'{structure_p}: expected one ct:producerCommit, found {sorted(commits)}')
    step = commits.pop()[:12]
    act = URIRef(f'{gi}/crosswalk-repoint/{step}')
    og.add((gi, PROV.wasGeneratedBy, act))
    og.add((act, RDF.type, PROV.Activity))
    og.add((act, RDF.type, CT.IriRepointing))
    for name, path in (('crosswalk', cw_p), ('el_structure_new', structure_p), ('el_text_new', text_p)):
        inp = URIRef(f'{act}/input/{name}')
        og.add((act, PROV.used, inp))
        og.add((inp, CT.sha256, Literal(hashlib.sha256(path.read_bytes()).hexdigest())))
    og.add((act, CT.producerCommit, Literal(code)))
    out_dir.mkdir(parents=True, exist_ok=True)
    out.serialize(destination=out_dir / aspect.name, format='trig')
    print(pid, 'retired IRIs', len(m) + len({o for gone, _ in found_new.values() for o in gone}),
          'references re-pointed', n, 'quotes and items placed', checked,
          'now in more than one element', sum(1 for gone, ch in found_new.values() if len(ch) > len(gone)))


if __name__ == '__main__':
    main()
