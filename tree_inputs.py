"""Activity test trees, step 1: program gathers the evidence for each SoA Activity that has test-like details. No AI.

For each Activity with an accepted (or auto-accepted) link to a published Activity detail entry of a test-like kind
(panels, measurements, lab_and_purpose, endpoint_assays, genetic_testing, immunogenicity), collect:
  - the entries with their detail items (scope as linked) and the transcript elements the items were found in;
  - the SoA footnotes soa-tables attaches to the Activity row or to one of its cells (st:UnifiedAnnotation);
  - units: every transcript text element on the pages where those items and quotes were found, in printed order,
    each with its printed context (section heading, list lead, column header, column group) from the context graph.
Units get local ids (u1, ...), footnotes f1, ...; the model never sees IRIs.

Usage: python3 tree_inputs.py PID STRUCTURE_TRIG TEXT_TRIG CONTEXT_TRIG CSP_JSON DETAILS_TRIG VIEW_JSON FACTS_TRIG OUT_JSON
"""
import json
import re
import sys
from pathlib import Path

from rdflib import Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF

from lab_align import CT, load, sha256_file, transcript_index

RULE_VERSION = "tree-inputs 0.1.0"
ST = Namespace("https://kerfors.github.io/soa-tables/id/terms/")
TEST_KINDS = {"panels", "measurements", "lab_and_purpose", "endpoint_assays", "genetic_testing", "immunogenicity"}


def page_of(iri):
    m = re.search(r"/el/p(\d+)-", str(iri))
    return int(m.group(1)) if m else None


def doc_order(csp):
    """Printed order of transcript ids: depth-first walk of the extract record."""
    order = {}

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("id"), str) and x["id"] not in order:
                order[x["id"]] = len(order)
            for k in ("cover", "front", "body", "appended", "children", "items", "paragraphs", "parts"):
                if k in x:
                    walk(x[k])
            for v in x.values():
                if isinstance(v, (list, dict)):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(csp)
    return order


def main():
    pid, struct_p, text_p, ctx_p, csp_p, det_p, view_p, facts_p, out_p = sys.argv[1:10]
    text, by_page, image_pages, kind_of, parent = transcript_index(struct_p, text_p)
    s = load(struct_p)
    title, pos, within = {}, {}, {}
    for g in s.graphs():
        for e, v in g.subject_objects(DCTERMS.title):
            ident = g.value(e, DCTERMS.identifier)
            title[e] = f"{ident} {v}" if ident else str(v)
        for e, v in g.subject_objects(CT.position):
            pos[e] = int(v)
        for e, v in g.subject_objects(CT.withinSection):
            within[e] = v
    ctx = {"heading": {}, "list_lead": {}, "column_header": {}, "column_group": {}}
    for g in load(ctx_p).graphs():
        for e, v in g.subject_objects(CT.withinSection):
            within.setdefault(e, v)
        for e, v in g.subject_objects(CT.listLead):
            ctx["list_lead"][e] = v
        for e, v in g.subject_objects(CT.columnHeader):
            ctx["column_header"].setdefault(e, []).append(v)
        for e, v in g.subject_objects(CT.columnGroup):
            ctx["column_group"].setdefault(e, []).append(v)

    order = doc_order(json.loads(Path(csp_p).read_text()))

    def okey(e):
        x, steps, tail = e, 0, []
        while x is not None and steps < 10:
            local = str(x).rsplit("/el/", 1)[-1]
            if local in order:
                return (order[local], tuple(reversed(tail)))
            m = re.search(r"-c(\d+)$", local)
            tail.append(int(m.group(1)) if m else pos.get(x, 0))
            x = parent.get(x)
            steps += 1
        return (10 ** 9, (str(e),))

    def lead_of(e):
        """List lead of the list that holds element e (list item -> list -> lead paragraph)."""
        x, steps = e, 0
        while x is not None and steps < 4:
            if x in ctx["list_lead"]:
                return ctx["list_lead"][x]
            x = parent.get(x)
            steps += 1
        return None

    # published Activity details: entries -> items/quotes -> foundIn elements
    d = load(det_p)
    found = {}
    for g in d.graphs():
        for x, el in g.subject_objects(CT.foundIn):
            found.setdefault(str(x), []).append(el)
    view = json.loads(Path(view_p).read_text())
    base = view["graph"]
    acts = []
    entry_ids = set()
    for r in view["rows"]:
        if r["kind"] != "activity" or r["status"] == "rejected":
            continue
        links = [l for l in r["links"] if l["entry_id"].split("-")[0] in TEST_KINDS
                 and l.get("decision") != "reject" and l.get("status", "") != "rejected"]
        if not links:
            continue
        acts.append({"xact_id": r["xact_id"], "name": r["activity"], "iri": r["iri"], "links": links})
        entry_ids.update(l["entry_id"] for l in links)

    # elements where the items and quotes of those entries were found -> pages
    entries = {}
    pages = set()
    for eid in sorted(entry_ids):
        e = view["entries"][eid]
        items = []
        for k, it in enumerate(e.get("items", []), start=1):
            els = found.get(f"{base}/{eid}/item/{k}", [])
            items.append({"n": k, "item": it["item"], "status": it["status"], "elements": [str(x) for x in els]})
            pages.update(p for p in (page_of(x) for x in els) if p)
        quotes = []
        for k, q in enumerate(e.get("quotes", []), start=1):
            els = found.get(f"{base}/{eid}/quote/{k}", [])
            quotes.append({"page": q["page"], "quote": q["quote"], "elements": [str(x) for x in els]})
            pages.update(p for p in (page_of(x) for x in els) if p)
        entries[eid] = {"kind": e["kind"], "label": e["label"], "attrs": e.get("attrs", {}), "pages": e.get("pages", []),
                        "sections": e.get("sections", []), "items": items, "quotes": quotes}

    # SoA pages carry the SoA box, read by soa-tables: footnotes come from there instead
    soa_pages = set()
    for g in s.graphs():
        for b, t in g.subject_objects(DCTERMS.hasPart):
            if "/soa-tables-v1/" not in str(t):
                continue
            a, z = g.value(b, CT.firstPage), g.value(b, CT.lastPage)
            if a is not None:
                pa = int(str(a).rsplit("/page/", 1)[1])
                pz = int(str(z).rsplit("/page/", 1)[1]) if z is not None else pa
                soa_pages.update(range(pa, pz + 1))
    unit_pages = sorted(p for p in pages if p not in soa_pages)

    units, uid_of = [], {}
    for p in unit_pages:
        for e in sorted(by_page.get(p, []), key=okey):
            if str(e) in uid_of or not text[e].strip():
                continue
            uid = f"u{len(units) + 1}"
            uid_of[str(e)] = uid
            u = {"id": uid, "element": str(e), "page": p, "type": kind_of.get(e, ""), "text": text[e]}
            sec = within.get(e)
            if sec is not None and sec in title:
                u["section"] = title[sec]
            lead = lead_of(e)
            if lead is not None and lead in text:
                u["list_lead"] = text[lead]
            hs = [text[h] for h in ctx["column_header"].get(e, []) if h in text]
            if hs:
                u["column_header"] = " / ".join(hs)
            gs = [text[h] for h in ctx["column_group"].get(e, []) if h in text]
            if gs:
                u["column_group"] = " / ".join(gs)
            units.append(u)

    # SoA footnotes per Activity (row or cell), from the soa-tables facts graph
    f = load(facts_p)
    fns, fid_of = [], {}
    act_fn = {}
    for g in f.graphs():
        cell_act = {c: a for c, a in g.subject_objects(ST.activity)}
        col_label = {c: str(v) for c, v in g.subject_objects(ST.compositeLabel)}
        cell_col = {c: v for c, v in g.subject_objects(ST.column)}
        for n in g.subjects(RDF.type, ST.UnifiedAnnotation):
            t = g.value(n, ST.text)
            if t is None:
                continue
            targets = {str(a): None for a in g.objects(n, ST.refersToActivity)}
            for c in g.objects(n, ST.refersToCell):
                a = cell_act.get(c)
                if a is not None:
                    col = col_label.get(cell_col.get(c))
                    targets.setdefault(str(a), [])
                    if targets[str(a)] is not None and col:
                        targets[str(a)].append(col)
            for a, cols in targets.items():
                if str(n) not in fid_of:
                    fid_of[str(n)] = f"f{len(fns) + 1}"
                    fns.append({"id": fid_of[str(n)], "iri": str(n), "text": str(t)})
                act_fn.setdefault(a, []).append({"id": fid_of[str(n)], "cells": cols or []})

    out_acts = []
    for a in acts:
        ents = []
        for l in a["links"]:
            e = entries[l["entry_id"]]
            scope = l["items"] if l["scope"] == "items" else [it["n"] for it in e["items"]]
            ents.append({"entry": l["entry_id"], "kind": e["kind"], "label": e["label"], "attrs": e["attrs"],
                         "link_status": l.get("status") or ("auto-accepted" if l.get("program_check") or l["by"] == "name match" else "accepted"),
                         "items": [{"ref": f"{l['entry_id']}/{it['n']}", "item": it["item"],
                                    "units": [uid_of[x] for x in it["elements"] if x in uid_of]}
                                   for it in e["items"] if it["n"] in scope],
                         "quote_units": sorted({uid_of[x] for q in e["quotes"] for x in q["elements"] if x in uid_of},
                                               key=lambda u: int(u[1:]))})
        out_acts.append({"xact_id": a["xact_id"], "name": a["name"], "iri": a["iri"], "entries": ents,
                         "soa_footnotes": act_fn.get(a["iri"], [])})

    out = {"protocol_id": pid, "rule_version": RULE_VERSION,
           "inputs": {k: sha256_file(v) for k, v in
                      (("structure", struct_p), ("text", text_p), ("context", ctx_p), ("details", det_p),
                       ("view", view_p), ("facts", facts_p))},
           "graph": base, "activities": out_acts, "units": units, "footnotes": fns,
           "unit_pages": unit_pages, "soa_pages_skipped": sorted(pages & soa_pages),
           "image_pages": sorted(set(unit_pages) & set(image_pages))}
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(pid, "activities", len(out_acts), "units", len(units), "footnotes", len(fns), "pages", unit_pages,
          "image pages", out["image_pages"])


if __name__ == "__main__":
    main()
