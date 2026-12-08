"""Lab appendix pilot, step 1: carry over the soa2usdm lab panels and align them with the transcript.

Reads, per protocol:
  - soa2usdm-collections context/{pid}_protocol_context.json   panels[] (AI reading, page + quote)
  - soa2usdm-collections panels/{pid}_panel_context_members.json  SoA panel rows linked by name rule 1.0.0
  - soa-tables-collections consolidated.json + facts.trig         Activity IRIs (u-tNN-rNN) by display order
  - doc-transcript structure + text graphs (private text)          page anchors, element text

Writes one JSON per protocol with, per context panel: quote checks, analyte coverage, transcript bindings and the
name-rule Activity links. No AI here.

Usage: python3 lab_align.py PID CONTEXT_JSON MEMBERS_JSON CONSOLIDATED_JSON FACTS_TRIG STRUCTURE_TRIG TEXT_TRIG OUT_JSON
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from rdflib import Dataset, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
ST = Namespace("https://kerfors.github.io/soa-tables/id/terms/")
RULE_VERSION = "lab-align 0.3.0"


def norm(s):
    """Quote-hash normalisation of the override layer: letters and digits, lower case."""
    return "".join(ch for ch in s.lower() if ch.isalnum())


def quote_hash(s):
    return hashlib.sha256(norm(s).encode("utf-8")).hexdigest()


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def page_no(iri):
    return int(str(iri).rsplit("/page/", 1)[1])


def load(path):
    ds = Dataset()
    ds.parse(path, format="trig")
    return ds


def transcript_index(structure_trig, text_trig):
    s = load(structure_trig)
    t = load(text_trig)
    on_page = {}
    parent = {}
    types = {}
    image_pages = set()
    for g in s.graphs():
        for e, p in g.subject_objects(CT.onPage):
            on_page.setdefault(e, set()).add(page_no(p))
        for e, p in g.subject_objects(CT.firstPage):
            last = g.value(e, CT.lastPage)
            on_page.setdefault(e, set()).update(range(page_no(p), (page_no(last) if last else page_no(p)) + 1))
        for e, p in g.subject_objects(DCTERMS.isPartOf):
            parent[e] = p
        for e, c in g.subject_objects(RDF.type):
            types.setdefault(e, set()).add(c)
            if c == CT.ImagePage:
                image_pages.add(page_no(e))
    text = {}
    for g in s.graphs():
        # headings (dct:title) and box captions (ct:text) are public and live in the structure graph
        for e, v in g.subject_objects(DCTERMS.title):
            if CT.TocEntry not in types.get(e, ()):
                ident = g.value(e, DCTERMS.identifier)
                text[e] = f"{ident} {v}" if ident else str(v)
        for e, v in g.subject_objects(CT.text):
            text[e] = str(v)
    markers = {}
    for g in s.graphs():
        for e, m in g.subject_objects(CT.marker):
            markers[e] = str(m)
    for g in t.graphs():
        for e, v in g.subject_objects(CT.text):
            # the printed list marker ("6.", "a)") is kept apart in the structure graph; quotes often include it
            text[e] = f"{markers[e]} {v}" if e in markers else str(v)

    def pages_of(e):
        seen = 0
        while e is not None and seen < 20:
            if e in on_page:
                return on_page[e]
            e = parent.get(e)
            seen += 1
        return set()

    by_page = {}
    for e, v in text.items():
        for p in pages_of(e):
            by_page.setdefault(p, []).append(e)
    for p in by_page:
        by_page[p].sort(key=str)
    kind = {}
    for e in text:
        names = sorted(str(c).rsplit("/", 1)[-1].rsplit("#", 1)[-1] for c in types.get(e, ()))
        kind[e] = names[0] if names else ""
    return text, by_page, image_pages, kind, parent


def section_index(structure_trig):
    """Printed sections (structure) and TOC entries, with physical page ranges, for section context and references."""
    s = load(structure_trig)
    secs = {}
    toc = []
    labels = []
    parent = {}
    within = {}
    for g in s.graphs():
        for e, p in g.subject_objects(DCTERMS.isPartOf):
            parent[e] = p
        for pg, lab in g.subject_objects(CT.pageLabel):
            if str(lab).isdigit():
                labels.append((page_no(pg), int(str(lab))))
        for pg, sec in g.subject_objects(CT.withinSection):
            if (pg, RDF.type, CT.ImagePage) in g:
                within[page_no(pg)] = sec
        for e in g.subjects(RDF.type, CT.Section):
            f, l = g.value(e, CT.firstPage), g.value(e, CT.lastPage)
            secs[e] = {"iri": str(e), "identifier": str(g.value(e, DCTERMS.identifier) or ""),
                       "title": str(g.value(e, DCTERMS.title) or ""),
                       "pages": list(range(page_no(f), page_no(l) + 1)) if f and l else [], "from": "structure"}
        for e in g.subjects(RDF.type, CT.TocEntry):
            pl = g.value(e, CT.printedPageLabel)
            toc.append({"iri": str(e), "position": int(g.value(e, CT.position)),
                        "identifier": str(g.value(e, CT.printedLabel) or ""),
                        "title": str(g.value(e, CT.printedTitle) or ""),
                        "printed_page": int(str(pl)) if pl is not None and str(pl).isdigit() else None})
    toc.sort(key=lambda t: t["position"])

    def physical(printed):
        best = min(labels, key=lambda x: abs(x[1] - printed))
        return printed + best[0] - best[1]

    # without printed page labels the TOC cannot be placed on physical pages: no TOC fallback for this document
    numbered = [t for t in toc if t["printed_page"] is not None] if labels else []
    for i, t in enumerate(numbered):
        start = physical(t["printed_page"])
        nxt = next((u for u in numbered[i + 1:] if not u["identifier"].startswith(t["identifier"] + ".")
                    or not t["identifier"]), None)
        end = physical(nxt["printed_page"]) if nxt else start
        t["pages"] = list(range(start, max(start, end) + 1))
        t["from"] = "toc"
    return secs, numbered, parent, within


def sections_by_page(quotes, analytes, pages, image_pages, secs, toc, parent):
    """Section in force on each page of the panel: from the bound elements on that page (deepest printed section);
    on an image page, the last TOC entry that starts on or before the page."""
    def sec_of(e):
        x = URIRef(e)
        while x is not None and x not in secs:
            x = parent.get(x)
        return secs[x] if x is not None else None
    by_page = {}
    for q in quotes:
        if q["found"]:
            for e in q["found"]["elements"]:
                d = sec_of(e)
                if d:
                    by_page.setdefault(q["found"]["page"], []).append(d)
    out = {}
    for pg in pages:
        if by_page.get(pg):
            out[pg] = max(by_page[pg], key=lambda d: d["identifier"].count(".") + (1 if d["identifier"] else 0))
        elif pg in image_pages:
            before = [t for t in toc if t["pages"] and t["pages"][0] <= pg and t["identifier"]]
            out[pg] = max(before, key=lambda t: (t["pages"][0], t["position"])) if before else None
        else:
            out[pg] = None
    return out


def resolve_reference(kind, target, secs, toc):
    """A printed reference ('section 10.3', 'appendix 2') to a printed section, else to a TOC entry."""
    if kind == "section":
        hit = [d for d in secs.values() if d["identifier"] == target] or [t for t in toc if t["identifier"] == target]
    elif kind == "appendix":
        rx = re.compile(rf"^appendix\s+{re.escape(target)}\b", re.I)
        hit = [d for d in secs.values() if rx.search(d["title"])] or [t for t in toc if rx.search(t["title"])]
    else:
        hit = []
    return hit[0] if len(hit) == 1 else None


def activity_iris(consolidated_json, facts_trig):
    cons = json.loads(Path(consolidated_json).read_text())
    f = load(facts_trig)
    by_order = {}
    for g in f.graphs():
        for a in g.subjects(RDF.type, ST.UnifiedActivity):
            o = g.value(a, ST.displayOrder)
            by_order[int(o)] = (a, str(g.value(a, ST.name)), str(g.value(a, ST.qualifiedKey)))
    out = {}
    for act in cons["unified_activities"]:
        iri, name, qkey = by_order[act["display_order"]]
        if name != act["activity_name"]:
            raise SystemExit(f"name mismatch at display order {act['display_order']}: {name!r} vs {act['activity_name']!r}")
        out[act["xact_id"]] = {"iri": str(iri), "name": name, "parent_name": act["parent_name"], "qualified_key": qkey}
    return out


def find_quote(q, pages, text, by_page):
    """Quote found when its normalised form is inside one element or inside the run of elements on the page."""
    nq = norm(q)
    if not nq:
        return None
    for p in pages:
        els = by_page.get(p, [])
        hits = [e for e in els if nq in norm(text[e])]
        if hits:
            return {"page": p, "elements": [str(hits[0])], "how": "in one element"}
        joined = ""
        spans = []
        for e in els:
            n = norm(text[e])
            spans.append((len(joined), len(joined) + len(n), e))
            joined += n
        i = joined.find(nq)
        if i >= 0:
            j = i + len(nq)
            bound = [str(e) for a, b, e in spans if a < j and b > i]
            return {"page": p, "elements": bound, "how": "across elements"}
    for p in pages:
        els = by_page.get(p, [])
        words = [w for w in (norm(x) for x in re.split(r"\s+", q)) if w]
        bound = []
        for w in words:
            hit = next((e for e in els if w in norm(text[e])), None)
            if hit is None:
                break
            if str(hit) not in bound:
                bound.append(str(hit))
        else:
            return {"page": p, "elements": bound, "how": "all words, order differs"}
    return None


def analyte_elements(analyte, pages, text, by_page):
    """Elements on the panel's pages whose text holds the analyte's head (text before the first '(' or ',')."""
    head = re.split(r"[(,;]", analyte, maxsplit=1)[0]
    nh = norm(head)
    if len(nh) < 2:
        return []
    out = []
    for p in pages:
        for e in by_page.get(p, []):
            if nh in norm(text[e]):
                out.append(str(e))
    return out


def main():
    pid, ctx_p, mem_p, cons_p, facts_p, struct_p, text_p, out_p = sys.argv[1:9]
    ctx = json.loads(Path(ctx_p).read_text())
    mem = json.loads(Path(mem_p).read_text())
    acts = activity_iris(cons_p, facts_p)
    text, by_page, image_pages, kind, parent = transcript_index(struct_p, text_p)

    links = {}
    for row in mem["rows"]:
        for nm in row["names"]:
            for cp in nm["context_panels"]:
                links.setdefault(cp, []).append({"xact_id": row["xact_id"], **acts[row["xact_id"]],
                                                 "soa_name": row["activity_name"], "by": "name rule 1.0.0"})
    panel_rows = [{"xact_id": r["xact_id"], **acts[r["xact_id"]], "link": r["link"]} for r in mem["rows"]]

    secs, toc, sparent, within = section_index(struct_p)
    cons = json.loads(Path(cons_p).read_text())
    references = []
    for a in cons["unified_annotations"]:
        for r in a.get("document_references", []):
            res = resolve_reference(r["kind"], r["target"], secs, toc)
            for x in a["referenced_xacts"]:
                references.append({"xact_id": x, **acts[x], "annotation": a["xannot_id"], "kind": r["kind"],
                                   "target": r["target"], "resolved": res})

    panels = []
    for i, p in enumerate(ctx["panels"], start=1):
        pages = sorted({e["page"] for e in p.get("evidence", [])})
        on_image = [pg for pg in pages if pg in image_pages]
        quotes = []
        for ev in p.get("evidence", []):
            hit = find_quote(ev["quote"], [ev["page"]], text, by_page)
            shifted = None
            if hit is None and ev["page"] not in image_pages:
                shifted = find_quote(ev["quote"], [ev["page"] - 1, ev["page"] + 1], text, by_page)
            quotes.append({"page": ev["page"], "quote": ev["quote"], "quote_sha256": quote_hash(ev["quote"]),
                           "image_page": ev["page"] in image_pages,
                           "found": hit, "found_on_other_page": shifted})
        analytes = []
        for a in p["analytes"]:
            els = analyte_elements(a, pages, text, by_page)
            analytes.append({"analyte": a, "elements": els, "covered": bool(els)})
        bound = sorted({e for q in quotes if q["found"] for e in q["found"]["elements"]}
                       | {e for a in analytes for e in a["elements"]})
        page_secs = sections_by_page(quotes, analytes, pages, image_pages, secs, toc, sparent)
        sec_list = []
        for d in page_secs.values():
            if d and d["iri"] not in [x["iri"] for x in sec_list]:
                sec_list.append({k: d[k] for k in ("iri", "identifier", "title", "from")})
        referenced_by = []
        for r in references:
            rs = r["resolved"]
            if not rs:
                continue
            hit = any(d and (d["identifier"] == rs["identifier"] or d["identifier"].startswith(rs["identifier"] + "."))
                      and rs["identifier"] for d in page_secs.values())
            if hit:
                referenced_by.append({k: r[k] for k in ("xact_id", "iri", "name", "kind", "target", "annotation")})
        panels.append({
            "panel_id": f"lp{i:02d}",
            "sections": sec_list,
            "referenced_by_soa_notes": referenced_by,
            "panel_name": p["panel_name"],
            "specimen": p.get("specimen"),
            "lab": p.get("lab"),
            "pages": pages,
            "image_pages": on_image,
            "quotes": quotes,
            "analytes": analytes,
            "bound_elements": [{"iri": e, "kind": kind.get(URIRef(e), "")} for e in bound],
            "activity_links": links.get(f"/panels/{i - 1}", []),
            "checks": {
                "quotes_found": sum(1 for q in quotes if q["found"]),
                "quotes_total": len(quotes),
                "quotes_on_image_pages": sum(1 for q in quotes if q["image_page"]),
                "quotes_found_on_other_page": sum(1 for q in quotes if q["found_on_other_page"]),
                "analytes_covered": sum(1 for a in analytes if a["covered"]),
                "analytes_total": len(analytes),
            },
        })

    out = {
        "protocol_id": pid,
        "rule_version": RULE_VERSION,
        "inputs": {
            "protocol_context": {"sha256": sha256_file(ctx_p), "prompt_version": ctx["provenance"]["prompt_version"],
                                 "model": ctx["provenance"]["model"], "pdf_sha256": ctx["provenance"]["pdf_sha256"]},
            "panel_context_members": {"sha256": sha256_file(mem_p), "name_rule_version": mem["name_rule_version"]},
            "consolidated": {"sha256": sha256_file(cons_p)},
            "facts": {"sha256": sha256_file(facts_p)},
            "structure": {"sha256": sha256_file(struct_p)},
            "text": {"sha256": sha256_file(text_p)},
        },
        "soa_panel_rows": panel_rows,
        "soa_note_references": references,
        "panels": panels,
    }
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
