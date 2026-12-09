"""Section links, step 1: program candidates for links from eligibility, objectives/endpoints and safety text to SoA
Activities. No AI here.

Section kind comes from the printed heading of the element's section or of a parent section (rules below). Unit of
evidence: one text element (paragraph, list item, labelled item, note); table cells are joined per table row and the
row is the unit. Candidates per unit:
  - name: a consolidated Activity name or name variation (also without its parenthesis), whole word;
  - item: a detail item already published for that Activity (view JSON of the Activity details), whole word, only
    where no name of that Activity matched.

Usage: python3 section_candidates.py PID STRUCTURE_TRIG TEXT_TRIG CONTEXT_TRIG CONSOLIDATED_JSON VIEW_JSON OUT_JSON
"""
import json
import re
import sys
from pathlib import Path

from rdflib import URIRef
from rdflib.namespace import DCTERMS, RDF

from lab_align import CT, load, sha256_file, transcript_index

RULE_VERSION = "section-candidates 0.1.0"

KINDS = [
    ("eligibility_criterion", re.compile(r"inclusion|exclusion|eligib", re.I), None),
    ("objective_endpoint", re.compile(r"objective|endpoint", re.I), re.compile(r"statistic|analys|estimand", re.I)),
    ("safety_passage", re.compile(r"hepatic|liver|\bdili\b|hy.s law|pregnan|contracept|dose modif|dose adjust|"
                                  r"stopping|discontinu|interrupt|safety follow|adverse event|\bsae|\baesi|"
                                  r"special interest", re.I), None),
]


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-zα-ωµ]+", " ", s.lower())).strip()


def page_of(iri):
    m = re.search(r"/el/p(\d+)-", str(iri))
    return int(m.group(1)) if m else None


def main():
    pid, struct_p, text_p, ctx_p, cons_p, view_p, out_p = sys.argv[1:8]
    text, by_page, image_pages, kind_of, parent = transcript_index(struct_p, text_p)
    s = load(struct_p)
    types, title, ident, within, pos = {}, {}, {}, {}, {}
    for g in s.graphs():
        for e, c in g.subject_objects(RDF.type):
            types.setdefault(e, set()).add(str(c).rsplit("/", 1)[-1])
        for e, v in g.subject_objects(DCTERMS.title):
            title[e] = str(v)
        for e, v in g.subject_objects(DCTERMS.identifier):
            ident[e] = str(v)
        for e, v in g.subject_objects(CT.withinSection):
            within[e] = v
        for e, v in g.subject_objects(CT.position):
            pos[e] = int(v)
    for g in load(ctx_p).graphs():
        for e, v in g.subject_objects(CT.withinSection):
            within.setdefault(e, v)

    def chain(sec):
        out = []
        while sec is not None and sec not in out and "Section" in types.get(sec, ()):
            out.append(sec)
            sec = parent.get(sec)
        return out

    def kind_of_el(el):
        sec = within.get(el)
        if sec is None:
            return None, None
        ch = chain(sec)
        for k, rx, not_rx in KINDS:
            if not_rx and any(not_rx.search(title.get(x, "")) for x in ch):
                continue
            for x in ch:
                if rx.search(title.get(x, "")):
                    return k, x
        return None, None

    def order(el):
        keys = []
        x = el
        while x is not None and "Section" not in types.get(x, ()) and len(keys) < 10:
            keys.append(pos.get(x, 0))
            x = parent.get(x)
        return (page_of(el) or 0, list(reversed(keys)), str(el))

    # units: text elements, cells joined per row
    units = {}
    for el, t in text.items():
        ty = types.get(el, set())
        if "Section" in ty or "TocEntry" in ty:
            continue
        up, inside_cell = parent.get(el), False
        while up is not None and "Section" not in types.get(up, ()):
            if "TableCell" in types.get(up, ()):
                inside_cell = True  # its text is part of the cell text
                break
            up = parent.get(up)
        if inside_cell:
            continue
        if "TableCell" in ty:
            row = parent.get(el)
            units.setdefault(row, {"cells": []})["cells"].append((str(el), t))
        else:
            units[el] = {"text": t}
    for row, u in units.items():
        if "cells" in u:
            u["text"] = " | ".join(t for _, t in sorted(u.pop("cells")))

    cons = json.loads(Path(cons_p).read_text())
    acts = {a["xact_id"]: a for a in cons["unified_activities"] if not a.get("is_section_header")}
    lex = {}
    for x, a in acts.items():
        for n in {a["activity_name"], *a.get("name_variations", [])}:
            for v in {n, re.sub(r"\([^)]*\)", "", n)}:
                k = norm(v)
                if len(k) >= 3:
                    lex.setdefault(k, set()).add(x)
    view = json.loads(Path(view_p).read_text())
    ilex = {}
    for r in view["rows"]:
        if r["kind"] != "activity" or r["status"] == "rejected":
            continue
        for l in r["links"]:
            its = [it["item"] for it in view["entries"][l["entry_id"]].get("items", [])]
            if l["scope"] == "items":  # only the listed items go with this Activity
                its = [its[k - 1] for k in l["items"] if 1 <= k <= len(its)]
            for v0 in its:
                for v in {v0, re.sub(r"\([^)]*\)", "", v0), *re.findall(r"\(([^)]*)\)", v0)}:
                    k = norm(v)
                    if len(k) >= 3 and k not in lex:
                        ilex.setdefault(k, set()).add(r["xact_id"])
    rx = re.compile(r"\b(" + "|".join(sorted(map(re.escape, lex), key=len, reverse=True)) + r")\b")
    irx = re.compile(r"\b(" + "|".join(sorted(map(re.escape, ilex), key=len, reverse=True)) + r")\b") if ilex else None

    sections = {}
    for el in sorted(units, key=order):
        k, sec = kind_of_el(el)
        if not k:
            continue
        t = units[el]["text"]
        nt = norm(t)
        cands = {}
        for m in rx.finditer(nt):
            for x in lex[m.group(1)]:
                cands.setdefault(x, {"xact_id": x, "by": "name", "matched": m.group(1)})
        if irx:
            for m in irx.finditer(nt):
                for x in ilex[m.group(1)]:
                    cands.setdefault(x, {"xact_id": x, "by": "item", "matched": m.group(1)})
        sk = str(sec)
        if sk not in sections:
            numbered = next((x for x in chain(sec) if x in ident), None)
            sections[sk] = {"section": sk, "identifier": ident.get(numbered, ""),
                            "numbered_title": title.get(numbered, ""), "title": title.get(sec, ""),
                            "kind": k, "units": []}
        sections[sk]["units"].append({
            "element": str(el), "type": "TableRow" if "TableRow" in types.get(el, ()) else
            "/".join(sorted(types.get(el, {"?"}))), "page": page_of(el), "text": t,
            "candidates": sorted(cands.values(), key=lambda c: c["xact_id"])})

    out = {"protocol_id": pid, "rule_version": RULE_VERSION,
           "inputs": {"structure": sha256_file(struct_p), "text": sha256_file(text_p), "context": sha256_file(ctx_p),
                      "consolidated": sha256_file(cons_p), "view": sha256_file(view_p)},
           "activities": [{"xact_id": x, "name": a["activity_name"], "parent": a["parent_name"]}
                          for x, a in acts.items()],
           "sections": list(sections.values())}
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
