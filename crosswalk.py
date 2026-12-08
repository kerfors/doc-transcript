"""IRI crosswalk and check C9: from the previously published build of one protocol to a new build.

    python3 crosswalk.py OLD_DIR NEW_DIR PID PREV_CROSSWALK|- OUT_DIR

OLD_DIR holds the published build ({pid}_csp_structure.trig and {pid}_csp_text.trig, the text graph is local),
NEW_DIR the new build (same files and {pid}_checks.json). PREV_CROSSWALK is the published {pid}_crosswalk.trig or
'-' when there is none yet. Writes OUT_DIR/{pid}_crosswalk.trig (cumulative: the earlier steps' graphs unchanged,
plus one named graph for this step) and adds 'C9 IRI stability' to NEW_DIR/{pid}_checks.json.

Element IRIs are minted from the printed start of each element (mint.py, D1-D7 Kerstin 2026-12-08). A published
element IRI is never deleted and never reused: every IRI of the old build that the new build does not mint gets one
entry here, found by code from the printed text of both builds (never by the model):
- dct:isReplacedBy  one new element starts with the same text (other family, page or occurrence), or one new element
                    on the same or a neighbouring page has nearly the same text (start corrected);
- ct:mergedInto     the old text lies inside one larger new element on the same or a neighbouring page;
- ct:splitInto      two or more new elements (8+ letters and digits each) on the same or a neighbouring page lie
                    inside the old text and hold at least 80% of it;
- ct:retiredAs ct:Retirement-noSuccessor   none of these; listed in C9 for review.
An element without letters or digits (an empty cell, a column) follows its parent: {old parent}{suffix} goes to
{new parent}{suffix} when the new build has it.
C9 fails when the new build mints an IRI that an earlier step retired, or when an old IRI is neither in the new
build nor in the crosswalk. Entries without successor do not fail C9; they are listed for review.
"""
import difflib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

from csp_transcribe.mint import START_CHARS, normalise

CT = Namespace('https://kerfors.github.io/doc-transcript/id/terms/')
NEAR = 0.8  # difflib ratio over the normalised full text for 'start corrected'
MIN_PART = 8  # letters and digits: shorter texts ('or', 'and/or') are not taken as parts of a split
COVER = 0.8  # the parts of a split together hold at least this share of the old text
RETIRING = (DCTERMS.isReplacedBy, CT.mergedInto, CT.splitInto, CT.retiredAs)


def load(d: Path, pid: str):
    ds = Dataset(default_union=True)
    ds.parse(d / f'{pid}_csp_structure.trig', format='trig')
    ds.parse(d / f'{pid}_csp_text.trig', format='trig')
    return ds


def elements(ds: Dataset):
    """Element IRI -> {page, parent, pos, text} from the structure and text graphs (all graphs merged)."""
    tr = [s for s in ds.subjects(RDF.type, CT.Transcription)]
    if len(tr) != 1:
        raise ValueError(f'expected one transcription, got {tr}')
    graph_iri = str(tr[0])
    base = graph_iri.rsplit('/', 1)[0] + '/el/'
    producer = str(ds.value(tr[0], CT.producerCommit))
    els = {}
    for s in set(ds.subjects()):
        si = str(s)
        if not si.startswith(base) or '/anchor/' in si[len(base):]:
            continue
        pg = ds.value(s, CT.onPage) or ds.value(s, CT.firstPage)
        parent = ds.value(s, DCTERMS.isPartOf)
        pos = ds.value(s, CT.position)
        t = ds.value(s, CT.text) or ds.value(s, CT.rawText) or ''
        if ds.value(s, DCTERMS.title) is not None:
            t = f"{ds.value(s, DCTERMS.identifier) or ''} {ds.value(s, DCTERMS.title)}"
        elif ds.value(s, CT.printedTitle) is not None:
            t = f"{ds.value(s, CT.printedLabel) or ''} {ds.value(s, CT.printedTitle)}"
        elif ds.value(s, CT.label) is not None and (s, RDF.type, CT.LabelledItem) in ds:
            t = f'{ds.value(s, CT.label)} {t}'
        if ds.value(s, CT.marker) is not None:
            t = f'{ds.value(s, CT.marker)} {t}'
        els[si] = {'page': int(str(pg).rsplit('/', 1)[1]) if pg is not None else None,
                   'parent': str(parent) if parent is not None else None,
                   'pos': int(pos) if pos is not None else None, 'text': normalise(str(t))}
    # lists and rows print no text of their own: the text of their parts in order (the start = the first part's)
    kids = {}
    for k, e in els.items():
        if e['parent'] in els:
            kids.setdefault(e['parent'], []).append(k)
    own = {k: e['text'] for k, e in els.items()}

    def joined(k):
        if own[k] or k not in kids:
            return own[k]
        parts = sorted(kids[k], key=lambda x: (els[x]['pos'] is None, els[x]['pos'] or 0, x))
        return ''.join(joined(x) for x in parts)
    for k, e in els.items():
        e['text'] = joined(k)
    # cells and columns carry no page: their row's or box's
    for k, e in els.items():
        p = e['parent']
        while e['page'] is None and p in els:
            e['page'] = els[p]['page']
            p = els[p]['parent']
    return graph_iri, base, producer, els


def near_pages(a, b):
    return a is not None and b is not None and abs(a - b) <= 1


def align(old, new, gone, added):
    """Entry per gone old IRI: (predicate, [new IRIs]) or (CT.retiredAs, None)."""
    out = {}
    for o in sorted(gone):
        e = old[o]
        t = e['text']
        if not t:
            continue
        start = t[:START_CHARS]
        cand = [n for n in new if near_pages(new[n]['page'], e['page']) and new[n]['text']]
        same_start = [n for n in added if new[n]['text'][:START_CHARS] == start]
        if len(same_start) == 1:
            out[o] = (DCTERMS.isReplacedBy, same_start)
            continue
        if len(same_start) > 1:
            same_start = [n for n in same_start if new[n]['page'] == e['page']] or same_start
            out[o] = (DCTERMS.isReplacedBy, sorted(same_start)[:1])
            continue
        into = [n for n in cand if t in new[n]['text'] and len(new[n]['text']) > len(t)]
        if into:
            out[o] = (CT.mergedInto, [min(into, key=lambda n: len(new[n]['text']))])
            continue
        parts = [n for n in cand if len(new[n]['text']) >= MIN_PART and new[n]['text'] in t]
        if len(parts) >= 2 and sum(len(new[n]['text']) for n in parts) >= COVER * len(t):
            out[o] = (CT.splitInto, sorted(parts))
            continue
        best = max(cand, key=lambda n: difflib.SequenceMatcher(None, t, new[n]['text']).ratio(), default=None)
        if best is not None and difflib.SequenceMatcher(None, t, new[best]['text']).ratio() >= NEAR:
            out[o] = (DCTERMS.isReplacedBy, [best])
            continue
        out[o] = (CT.retiredAs, None)
    # elements without text follow their parent
    for o in sorted(gone):
        if o in out:
            continue
        p = old[o]['parent']
        target = None
        if p in out and out[p][1] and len(out[p][1]) == 1 and o.startswith(p):
            cand = out[p][1][0] + o[len(p):]
            if cand in new:
                target = cand
        out[o] = (DCTERMS.isReplacedBy, [target]) if target else (CT.retiredAs, None)
    return out


def main():
    old_dir, new_dir, pid, prev, out_dir = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], Path(sys.argv[5])
    og, obase, oprod, old = elements(load(old_dir, pid))
    ng, nbase, nprod, new = elements(load(new_dir, pid))
    if og != ng:
        raise ValueError(f'different transcriptions: {og} vs {ng}')
    M = obase[:-len('/el/')]
    cw = Dataset()
    cw.bind('ct', CT); cw.bind('dct', DCTERMS); cw.bind('prov', PROV)
    retired = set()
    if prev != '-':
        cw.parse(prev, format='trig')
        for p in RETIRING:
            retired.update(str(s) for s, _, _ in cw.triples((None, p, None)))
    gone = set(old) - set(new)
    added = set(new) - set(old)
    entries = align(old, new, gone, added)
    here = Path(__file__).resolve().parent
    code = subprocess.check_output(['git', '-C', str(here), 'rev-parse', 'HEAD'], text=True).strip()
    step = URIRef(f'{M}/crosswalk/{oprod[:12]}-{nprod[:12]}')
    g = cw.graph(step)
    g.add((step, RDF.type, CT.IriCrosswalk))
    g.add((step, RDF.type, PROV.Activity))
    g.add((step, CT.fromProducerCommit, Literal(oprod)))
    g.add((step, CT.toProducerCommit, Literal(nprod)))
    g.add((step, PROV.used, URIRef(og)))
    g.add((step, PROV.wasAssociatedWith, URIRef(f'https://github.com/kerfors/doc-transcript/blob/{code}/crosswalk.py')))
    g.add((step, PROV.endedAtTime, Literal(datetime.now(timezone.utc).replace(microsecond=0).isoformat(), datatype=XSD.dateTime)))
    counts = {}
    no_successor = []
    for o, (pred, targets) in sorted(entries.items()):
        s = URIRef(o)
        g.add((s, PROV.wasInvalidatedBy, step))
        if pred == CT.retiredAs:
            g.add((s, CT.retiredAs, CT['Retirement-noSuccessor']))
            no_successor.append({'iri': o[len(obase):], 'page': old[o]['page'], 'text_start': old[o]['text'][:40]})
            key = 'no successor'
        else:
            for t in targets:
                g.add((s, pred, URIRef(t)))
            key = {DCTERMS.isReplacedBy: 'replaced', CT.mergedInto: 'merged', CT.splitInto: 'split'}[pred]
        counts[key] = counts.get(key, 0) + 1
    reused = sorted(i[len(nbase):] for i in set(new) & retired)
    unaccounted = sorted(i[len(obase):] for i in gone if i not in entries and i not in retired)
    out_dir.mkdir(parents=True, exist_ok=True)
    cw.serialize(destination=out_dir / f'{pid}_crosswalk.trig', format='trig')
    chk = new_dir / f'{pid}_checks.json'
    checks = json.loads(chk.read_text())
    checks['results']['C9 IRI stability'] = {
        'pass': not reused and not unaccounted,
        'detail': f'{len(old)} old element IRIs, {len(gone)} not minted again: {counts}; '
                  f'reused retired {reused[:5]}; unaccounted {unaccounted[:5]}'}
    checks['c9_no_successor'] = no_successor
    chk.write_text(json.dumps(checks, indent=1, ensure_ascii=False))
    print(pid, 'gone', len(gone), counts, 'reused', len(reused), 'unaccounted', len(unaccounted))


if __name__ == '__main__':
    main()
