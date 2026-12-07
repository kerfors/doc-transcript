"""Lab links to CDISC, step 1: match lab analytes in the Activity details graphs to SDTM CT LB test terms and COSMoS
Dataset Specializations, by program (no AI). Read-only on both sides.

Usage: python3 lab_cdisc_match.py COLLECTIONS_DIR CDISC_FOR_ALL_DIR OUT_JSON

COLLECTIONS_DIR    a soa-tables-collections checkout (reads collections/*/protocols/*/aspects/rdf/*_activity_details.trig
                   and collections/*/protocols/*/soa-tables/rdf/*_facts.trig for Activity names)
CDISC_FOR_ALL_DIR  a cdisc-for-all checkout (reads the Turtle files catalog.ttl lists for sdtm-ct, ncit-flat, cosmos,
                   links; each file's sha256 must be in catalog.ttl)

Rules (lab-cdisc-links 1.0.0):
  Text: panel items and single-test lab labels (detail kinds panels, lab_and_purpose).
  Variants: full text; text without the parenthesis; each part inside the parenthesis (split at , ; / " or ").
  Normalised: lower case, en/em dash to "-", whitespace collapsed, leading/trailing " .,;:*" removed.
  Step 1, test term: exact match of a variant against the LBTEST (C67154) and LBTESTCD (C65047) term rows: CDISC
    Submission Value, CDISC Synonym(s) (split at ";"), NCI Preferred Term; else NCIt synonyms (split at "|") and
    display name of the term's concept (link SDTM Terminology#Code). First variant that hits wins.
  Step 2, Dataset Specialization: the LB Specializations whose LBTESTCD row assigns the term (links.ttl
    assigned_term). One -> chosen. More -> narrowed in order by
      a) specimen words (urine / serum, plasma / blood) in item, detail specimen, detail method, panel label, Activity
         name, against LBSPEC; "blood" only if no source names serum, plasma or urine (it often names the draw);
      b) "dipstick" / "test strip" -> keep Specializations with LBMETHOD; no such word -> drop them;
      c) panel label / Activity words hematology, chemistry, urinalysis, coagulation, against LBCAT.
  Status: autoAccepted when the variant is the full text or the text without the parenthesis, the hit is in a CT
    column (not NCIt), there is one term code, the matched text is not in EXCEPTIONS, a non-full hit is longer than
    3 characters, and the Specialization is the only one, or was chosen by the detail's own specimen without the
    no-dipstick assumption, or COSMoS has none. Else toReview.
"""
import glob
import hashlib
import json
import re
import sys
from pathlib import Path

import pyoxigraph as ox

RULE_VERSION = "lab-cdisc-links 1.0.0"
EXCEPTIONS = {
    "pk": "abbreviation used in protocols for pharmacokinetics; never auto-accept (Kerstin 2026-12-07)",
    "thrombocytes": "CT term Thrombocytes is defined for nucleated (non-mammalian) thrombocytes; protocols mean "
                    "platelets (found by AI checker; Kerstin 2026-12-07)",
}
CT_COLS = {"CDISC Submission Value", "CDISC Synonym(s)", "NCI Preferred Term"}
NCIT_COLS = {"NCIt synonyms", "NCIt display name"}
GRAPHS = {"sdtm-ct": "base/sdtm-ct/sdtm-ct.ttl", "ncit-flat": "base/ncit-flat/ncit-flat.ttl",
          "cosmos": "base/cosmos/cosmos.ttl", "links": "linked/links.ttl"}
PFX = """PREFIX ct:  <https://kerfors.github.io/cdisc-for-all/def/sdtm-ct/SDTM%20Terminology#>
PREFIX ctl: <https://kerfors.github.io/cdisc-for-all/link/sdtm-ct/SDTM%20Terminology#>
PREFIX nci: <https://kerfors.github.io/cdisc-for-all/def/ncit-flat/Thesaurus#>
PREFIX ds:  <https://kerfors.github.io/cdisc-for-all/def/cosmos/cdisc_sdtm_dataset_specializations_latest#>
PREFIX dsl: <https://kerfors.github.io/cdisc-for-all/link/cosmos/cdisc_sdtm_dataset_specializations_latest#>
"""
LEXICON_RQ = PFX + """SELECT ?code ?term ?col ?name WHERE {
  VALUES ?cl { "C67154" "C65047" }
  ?term ct:Codelist%20Code ?cl ; ct:Code ?code .
  { ?term ct:CDISC%20Submission%20Value ?name . BIND("CDISC Submission Value" AS ?col) }
  UNION { ?term ct:CDISC%20Synonym%28s%29 ?name . BIND("CDISC Synonym(s)" AS ?col) }
  UNION { ?term ct:NCI%20Preferred%20Term ?name . BIND("NCI Preferred Term" AS ?col) }
  UNION { ?term ctl:Code ?c . ?c nci:synonyms ?name . BIND("NCIt synonyms" AS ?col) }
  UNION { ?term ctl:Code ?c . ?c nci:display%20name ?name . BIND("NCIt display name" AS ?col) }
}"""
GRID_RQ = PFX + """SELECT ?code ?term ?vlm ?short ?spec ?method ?cat WHERE {
  ?t ds:domain "LB" ; ds:sdtm_variable "LBTESTCD" ; ds:vlm_group_id ?vlm ; ds:short_name ?short ;
     dsl:assigned_term ?term . ?term ct:Code ?code .
  OPTIONAL { ?s ds:domain "LB" ; ds:vlm_group_id ?vlm ; ds:sdtm_variable "LBSPEC" .
             OPTIONAL { ?s ds:assigned_value ?s1 } OPTIONAL { ?s ds:value_list ?s2 } BIND(COALESCE(?s1, ?s2) AS ?spec) }
  OPTIONAL { ?m ds:domain "LB" ; ds:vlm_group_id ?vlm ; ds:sdtm_variable "LBMETHOD" .
             OPTIONAL { ?m ds:assigned_value ?m1 } OPTIONAL { ?m ds:value_list ?m2 } BIND(COALESCE(?m1, ?m2) AS ?method) }
  OPTIONAL { ?c ds:domain "LB" ; ds:vlm_group_id ?vlm ; ds:sdtm_variable "LBCAT" ; ds:assigned_value ?cat }
}"""
DETAILS_RQ = """PREFIX ct: <https://kerfors.github.io/doc-transcript/id/terms/>
SELECT ?ann ?kind ?label ?attrs ?item ?itext ?pos WHERE {
  ?ann ct:detailKind ?kind ; ct:label ?label .
  VALUES ?kind { ct:DetailKind-panels ct:DetailKind-lab_and_purpose }
  OPTIONAL { ?ann ct:attributesJson ?attrs }
  OPTIONAL { ?ann ct:hasItem ?item . ?item ct:text ?itext ; ct:position ?pos }
}"""
LINKS_RQ = """PREFIX ct: <https://kerfors.github.io/doc-transcript/id/terms/>
PREFIX st: <https://kerfors.github.io/soa-tables/id/terms/>
SELECT DISTINCT ?ann ?act ?name WHERE {
  ?ann ct:forActivityLink ?l . ?l ct:activity ?act ; ct:reviewStatus ?status .
  FILTER(?status != ct:ReviewStatus-rejected)
  OPTIONAL { ?act st:name ?name }
}"""
SPEC = [(r"\burin", {"URINE", "URINE SEDIMENT"}),
        (r"\bserum|\bplasma", {"SERUM OR PLASMA", "SERUM", "PLASMA", "PLATELET POOR PLASMA"}),
        (r"\bwhole blood|\bblood\b", {"BLOOD", "ARTERIAL BLOOD"})]
CAT = [(r"hematolog|haematolog", {"HEMATOLOGY"}), (r"chemistr", {"CHEMISTRY"}), (r"urinalysis", {"URINALYSIS"}),
       (r"coagulation", {"COAGULATION", "HEMATOLOGY"})]


def norm(s):
    s = str(s).lower().replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s).strip(" .,;:*")


def variants(t):
    out = [("full", norm(t))]
    m = re.match(r"^(.*?)\s*\((.*?)\)\s*(.*)$", t)
    if m:
        main = norm((m.group(1) + " " + m.group(3)).strip())
        if main:
            out.append(("main", main))
        for p in re.split(r"[,;/]| or ", m.group(2)):
            if norm(p):
                out.append(("paren", norm(p)))
    return out


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def rows(store, q):
    r = store.query(q, use_default_graph_as_union=True)
    vs = [v.value for v in r.variables]
    return [{v: (None if row[v] is None else row[v].value) for v in vs} for row in r]


def specs(text, table):
    out = set()
    for pat, vals in table:
        if text and re.search(pat, text, re.I):
            out |= vals
    return out


def main():
    coll, c4a, out_p = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    catalog = (c4a / "catalog.ttl").read_text()
    store = ox.Store()
    inputs = {"catalog.ttl": sha256(c4a / "catalog.ttl")}
    for g, f in GRAPHS.items():
        h = sha256(c4a / f)
        if h not in catalog:
            raise SystemExit(f"{f}: sha256 {h} not in catalog.ttl")
        inputs[f] = h
        store.bulk_load(path=str(c4a / f), format=ox.RdfFormat.TURTLE,
                        to_graph=ox.NamedNode(f"https://kerfors.github.io/cdisc-for-all/graph/{g}"))
    pin = re.search(r'dcat:version "([^"]+)"', catalog).group(1)

    lex = {}
    for r in rows(store, LEXICON_RQ):
        parts = (r["name"].split("|") if r["col"].startswith("NCIt")
                 else r["name"].split(";") if r["col"] == "CDISC Synonym(s)" else [r["name"]])
        for p in parts:
            if norm(p):
                lex.setdefault(norm(p), set()).add((r["code"], r["col"]))
    tcd = {r["code"]: r["term"] for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', '"C65047"'))}
    lbtest = {r["code"]: r["name"] for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', '"C67154"'))
              if r["col"] == "CDISC Submission Value"}
    grid = {}
    for r in rows(store, GRID_RQ):
        grid.setdefault(r["code"], []).append(r)

    def look(t):
        for src, cols in (("ct", CT_COLS), ("ncit", NCIT_COLS)):
            for tier, v in variants(t):
                hs = {h for h in lex.get(v, ()) if h[1] in cols}
                if hs:
                    return f"{src}_{tier}", v, sorted({h[0] for h in hs}), sorted({h[1] for h in hs})
        return None, None, [], []

    out = {"rule_version": RULE_VERSION, "cdisc_for_all_pin": pin, "exceptions": EXCEPTIONS, "inputs": inputs,
           "protocols": []}
    for f in sorted(glob.glob(str(coll / "collections/*/protocols/*/aspects/rdf/*_activity_details.trig"))):
        pid = Path(f).name.split("_activity_details")[0]
        facts = glob.glob(str(Path(f).parents[2] / "soa-tables/rdf/*_facts.trig"))
        ps = ox.Store()
        ps.bulk_load(path=f, format=ox.RdfFormat.TRIG)
        for ff in facts:
            ps.bulk_load(path=ff, format=ox.RdfFormat.TRIG)
        acts = {}
        for r in rows(ps, LINKS_RQ):
            acts.setdefault(r["ann"], {})[r["act"]] = r["name"]
        dets = {}
        for r in rows(ps, DETAILS_RQ):
            d = dets.setdefault(r["ann"], {"kind": r["kind"].rsplit("-", 1)[1], "label": r["label"],
                                           "attrs": json.loads(r["attrs"]) if r["attrs"] else {}, "items": {}})
            if r["item"]:
                d["items"][r["item"]] = (int(r["pos"]), r["itext"])
        links = []
        for ann in sorted(dets, key=lambda a: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", a)]):
            d = dets[ann]
            names = [n for n in acts.get(ann, {}).values() if n]
            targets = ([(ann, d["label"])] if d["kind"] == "lab_and_purpose"
                       else [(it, txt) for it, (pos, txt) in sorted(d["items"].items(), key=lambda x: x[1][0])])
            for target, text in targets:
                tier, v, codes, cols = look(text)
                ln = {"target": target, "detail": ann, "kind": d["kind"], "panel": d["label"], "text": text,
                      "activities": sorted(acts.get(ann, {})), "activity_names": names, "protocol_states":
                      {k: d["attrs"][k] for k in ("specimen", "method") if d["attrs"].get(k)},
                      "tier": tier, "matched": v, "codes": codes, "cols": cols}
                if len(codes) == 1:
                    c = codes[0]
                    ln.update({"code": c, "lbtest": lbtest.get(c), "cdisc_term": tcd.get(c)})
                    cand = grid.get(c, [])
                    ln["candidates"] = [g["vlm"] for g in cand]
                    ev = [("item", text), ("specimen_attr", d["attrs"].get("specimen")),
                          ("method_attr", d["attrs"].get("method")),
                          ("panel_label", d["label"] if d["kind"] == "panels" else None), ("activity", " ".join(names))]
                    how = None
                    if len(cand) == 1:
                        how = "single"
                    elif len(cand) > 1:
                        found = [(s, specs(t, SPEC)) for s, t in ev if specs(t, SPEC)]
                        specific = [(s, sp) for s, sp in found if not sp <= {"BLOOD", "ARTERIAL BLOOD"}]
                        for s, sp in (specific or found):
                            k = [g for g in cand if g["spec"] in sp]
                            if 0 < len(k) < len(cand):
                                cand, how = k, f"specimen:{s}"
                                break
                        if len(cand) > 1:
                            meth = any(re.search(r"dipstick|test strip", t or "", re.I) for _, t in ev)
                            k = [g for g in cand if (g["method"] is not None) == meth]
                            if 0 < len(k) < len(cand):
                                cand, how = k, (how + "+" if how else "") + ("method" if meth else "no-method")
                        if len(cand) > 1:
                            for s, t in ev:
                                ca = specs(t, CAT)
                                k = [g for g in cand if g["cat"] in ca]
                                if ca and 0 < len(k) < len(cand):
                                    cand, how = k, (how + "+" if how else "") + f"category:{s}"
                                    break
                    ln["specialization"] = cand[0]["vlm"] if len(cand) == 1 and grid.get(c) else None
                    ln["specialization_rule"] = how
                    ln["left"] = [g["vlm"] for g in cand] if grid.get(c) else []
                    ln["specialization_info"] = ({k: cand[0][k] for k in ("short", "spec", "method")}
                                                 if ln["specialization"] else None)
                ln["status"] = status(ln)
                links.append(ln)
        out["protocols"].append({"protocol_id": pid, "details_file": str(Path(f).relative_to(coll)),
                                 "details_sha256": sha256(f), "links": links})
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    n = [l for p in out["protocols"] for l in p["links"]]
    print(len(out["protocols"]), "protocols;", len(n), "texts;", sum(1 for l in n if l["status"] == "autoAccepted"),
          "autoAccepted;", sum(1 for l in n if l["status"] == "toReview"), "toReview")


def status(ln):
    if ln["tier"] is None:
        return "noMatch"
    if len(ln["codes"]) != 1 or ln["matched"] in EXCEPTIONS:
        return "toReview"
    if not ln["tier"].endswith("_full") and len(ln["matched"]) <= 3:
        return "toReview"
    if not ln["tier"].startswith("ct_") or ln["tier"] == "ct_paren":
        return "toReview"
    how = ln["specialization_rule"]
    if (how == "single" or not ln["candidates"] or (ln["specialization"] and how and
                                                    how.startswith("specimen:specimen_attr") and "no-method" not in how)):
        return "autoAccepted"
    return "toReview"


if __name__ == "__main__":
    main()
