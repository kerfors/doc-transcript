"""Objectives and endpoints, step 1: program gathers the printed O/E sections and the O/E Activity links. No AI.

O/E section: a section whose printed heading says "objective" or "endpoint" (not "rationale", "justification",
"statistic", "analys", "estimand"; spaces inside words ignored, for letter-spaced headings), with all its
subsections. Each such top section is one printing (for example the synopsis block and the body section). Units, per
printing, in printed order: every heading, paragraph, list item, labelled item, note, table cell and cell group label
printed there, with its printed context (section heading, list lead, column header, row, band and header flags);
local ids u1, ...; the model never sees IRIs. Table rows joined by ct:continuesRow share one row id.

O/E Activity links: every ct:ActivityLink of an Activity detail entry of kind objective_endpoint, with the quotes the
section-link reader gave for that Activity (one per link, from the section-link review sheet: the graph keeps the
quotes per entry, not per link).

Usage: python3 oe_inputs.py PID STRUCTURE_TRIG TEXT_TRIG CONTEXT_TRIG CSP_JSON DETAILS_TRIG FACTS_TRIG LINKS_CSV OUT_JSON
"""
import csv
import json
import re
import sys
from pathlib import Path

from rdflib import Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF

from lab_align import CT, load, sha256_file, transcript_index
from tree_inputs import doc_order

RULE_VERSION = "oe-inputs 0.2.0"
ST = Namespace("https://kerfors.github.io/soa-tables/id/terms/")
OE_TITLE = re.compile(r"objective|endpoint", re.I)
NOT_OE = re.compile(r"rationale|justification|statistic|analys|estimand", re.I)
UNIT_TYPES = {"Section", "Paragraph", "ListItem", "LabelledItem", "Note", "TableCell", "CellGroup", "BoxCaption"}


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def main():
    pid, struct_p, text_p, ctx_p, csp_p, det_p, facts_p, csv_p, out_p = sys.argv[1:10]
    text, by_page, image_pages, kind_of, parent = transcript_index(struct_p, text_p)
    s = load(struct_p)
    types, title, ident, within, pos, label, is_header, empty, cont, page = {}, {}, {}, {}, {}, {}, set(), set(), {}, {}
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
        for e, v in g.subject_objects(CT.label):
            label[e] = str(v)
        for e in g.subjects(CT.isHeader, None):
            is_header.add(e)
        for e in g.subjects(CT.printedEmpty, None):
            empty.add(e)
        for e, v in g.subject_objects(CT.continuesRow):
            cont[e] = v
        for e, p in g.subject_objects(CT.onPage):
            page[e] = int(str(p).rsplit("/page/", 1)[1])
    lead, colhead = {}, {}
    for g in load(ctx_p).graphs():
        for e, v in g.subject_objects(CT.withinSection):
            within.setdefault(e, v)
        for e, v in g.subject_objects(CT.listLead):
            lead[e] = v
        for e, v in g.subject_objects(CT.columnHeader):
            colhead.setdefault(e, []).append(v)

    order = doc_order(json.loads(Path(csp_p).read_text()))

    def okey(e):
        x, steps, tail = e, 0, []
        while x is not None and steps < 10:
            local = str(x).rsplit("/el/", 1)[-1]
            if local in order:
                return (order[local], tuple(reversed(tail)))
            m = re.search(r"-(?:c|g|i)(\d+)$", local)
            tail.append(int(m.group(1)) if m else pos.get(x, 0))
            x = parent.get(x)
            steps += 1
        return (10 ** 9, (str(e),))

    def up(e, typ, n=6):
        x = parent.get(e)
        while x is not None and n:
            if typ in types.get(x, ()):
                return x
            x = parent.get(x)
            n -= 1
        return None

    def chain(sec):
        out = []
        while sec is not None and sec not in out and "Section" in types.get(sec, ()):
            out.append(sec)
            sec = parent.get(sec)
        return out

    def printing_of(e):
        """Top O/E section of element e (sections: themselves), or None."""
        sec = e if "Section" in types.get(e, ()) else within.get(e)
        if sec is None:
            return None
        ch = chain(sec)
        if any(NOT_OE.search(re.sub(r"\s+", "", title.get(x, ""))) for x in ch):
            return None
        hits = [x for x in ch if OE_TITLE.search(re.sub(r"\s+", "", title.get(x, "")))]
        return hits[-1] if hits else None

    def page_of(e):
        x, n = e, 0
        while x is not None and n < 8:
            if x in page:
                return page[x]
            x = parent.get(x)
            n += 1
        m = re.search(r"/el/p(\d+)-", str(e))
        return int(m.group(1)) if m else None

    # candidate elements: everything that is in an O/E printing and prints text
    cands = set()
    for e in set(types) | set(text):
        t = types.get(e, set())
        if not (t & UNIT_TYPES):
            continue
        if printing_of(e) is None:
            continue
        cands.add(e)

    def printing_key(top):
        return parent.get(top) if "Section" in types.get(parent.get(top), ()) else top

    # O/E sections printed side by side under one parent section (a synopsis block of "Efficacy Objectives",
    # "Safety Objective", ...) are one printing; the printing is named by its first O/E section
    printings, first_top = {}, {}
    for e in sorted(cands, key=okey):
        top = printing_of(e)
        key = printing_key(top)
        first_top.setdefault(key, top)
        printings.setdefault(first_top[key], []).append(e)

    units, uid_of, rid_of = [], {}, {}
    out_printings = []
    for top in sorted(printings, key=okey):
        els = printings[top]
        pr = {"id": f"P{len(out_printings) + 1}", "element": str(top),
              "heading": norm(f"{ident.get(top, '')} {title.get(top, '')}"), "units": []}
        for e in els:
            t = types.get(e, set())
            if "Section" in t:
                txt = title.get(e, "")
            elif "CellGroup" in t:
                txt = label.get(e, "")
            else:
                txt = text.get(e, "")
            row = up(e, "TableRow")
            if "TableCell" in t and row is None:
                row = parent.get(e)
            if not txt.strip() and not (row is not None and row in empty):
                continue
            uid = f"u{len(units) + 1}"
            uid_of[e] = uid
            u = {"id": uid, "element": str(e), "printing": pr["id"], "page": page_of(e),
                 "type": ",".join(sorted(t & (UNIT_TYPES | {"ListLead", "RowGroup"}))), "text": norm(txt)}
            if "Section" in t and ident.get(e):
                u["number"] = ident[e]
            sec = within.get(e)
            if sec is not None and sec in title:
                u["section"] = norm(f"{ident.get(sec, '')} {title[sec]}")
                u["section_element"] = str(sec)
            x = e
            for _ in range(4):
                if x in lead:
                    u["list_lead"] = uid_of.get(lead[x], "") or norm(text.get(lead[x], ""))
                    u["list_lead_element"] = str(lead[x])
                    u["list_lead_text"] = norm(text.get(lead[x], ""))
                    break
                x = parent.get(x)
                if x is None:
                    break
            if row is not None:
                r0 = row
                seen = 0
                while r0 in cont and seen < 10:
                    r0 = cont[r0]
                    seen += 1
                rid_of.setdefault(r0, f"r{len(rid_of) + 1}")
                u["row"] = rid_of[r0]
                u["row_element"] = str(row)
                if row in is_header:
                    u["header_row"] = True
                if row in empty:
                    u["printed_empty"] = True
                cell = e if "TableCell" in t else up(e, "TableCell")
                if cell is not None:
                    m = re.search(r"-c(\d+)$", str(cell))
                    if m:
                        u["column"] = int(m.group(1))
                    hs = [norm(text.get(h, "")) for h in colhead.get(cell, []) if text.get(h, "").strip()]
                    if hs:
                        u["column_header"] = " / ".join(hs)
                        u["column_header_element"] = str(sorted(colhead[cell], key=str)[0])
                    if "TableCell" in t:
                        kids = [k for k in cands if parent.get(k) == e or up(k, "TableCell") == e]
                        if kids:
                            u["has_parts"] = True
            pr["units"].append(uid)
            units.append(u)
        out_printings.append(pr)

    # O/E Activity links with their quotes from the section-link review sheet
    names = {}
    for g in load(facts_p).graphs():
        for a, n in g.subject_objects(ST.name):
            names[str(a)] = str(n)
    d = load(det_p)
    entries = {}
    for g in d.graphs():
        for x in g.subjects(CT.detailKind, CT["DetailKind-objective_endpoint"]):
            e = entries.setdefault(str(x), {"entry": str(x), "label": str(g.value(x, CT.label) or ""),
                                            "quotes": [], "found_in": set(), "links": []})
            for q in g.objects(x, Namespace("http://www.w3.org/ns/oa#").hasTarget):
                qt = g.value(q, CT.text)
                if qt is not None:
                    e["quotes"].append(str(qt))
                for el in g.objects(q, CT.foundIn):
                    e["found_in"].add(str(el))
            for lk in g.objects(x, CT.forActivityLink):
                a = g.value(lk, CT.activity)
                e["links"].append({"link": str(lk), "activity": str(a), "name": names.get(str(a), ""),
                                   "status": str(g.value(lk, CT.reviewStatus)).rsplit("-", 1)[-1],
                                   "role": str(g.value(lk, CT.linkRole) or "").rsplit("-", 1)[-1]})
    sheet = [r for r in csv.DictReader(open(csv_p, encoding="utf-8"))
             if r["protocol"] == pid and r["kind"] == "objective_endpoint" and r["verdict"] != "reject"]
    links = []
    for e in sorted(entries.values(), key=lambda e: e["entry"]):
        for lk in e["links"]:
            qs = [r["quote"] for r in sheet if r["activity"] == lk["name"] and r["quote"] in e["quotes"]]
            prs = sorted({first_top[printing_key(printing_of(URIRef(x)))] for x in e["found_in"]
                          if printing_of(URIRef(x)) is not None}, key=okey)
            links.append({**lk, "entry": e["entry"], "entry_label": e["label"], "quotes": sorted(set(qs)),
                          "found_in": sorted(e["found_in"]),
                          "printing": next((p["id"] for p in out_printings if prs and p["element"] == str(prs[0])), "")})

    out = {"protocol_id": pid, "rule_version": RULE_VERSION,
           "inputs": {k: {"path": p, "sha256": sha256_file(p)} for k, p in
                      (("structure", struct_p), ("text", text_p), ("context", ctx_p), ("csp", csp_p),
                       ("details", det_p), ("facts", facts_p), ("links_csv", csv_p))},
           "printings": out_printings, "units": units, "links": links}
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(pid, "printings", len(out_printings), "units", len(units), "links", len(links),
          "links without quote", sum(1 for x in links if not x["quotes"]),
          "links outside printings", sum(1 for x in links if not x["printing"]))


if __name__ == "__main__":
    main()
