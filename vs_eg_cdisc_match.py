"""Vital signs and ECG links to CDISC, step 1: match measurement items in the Activity details graphs to SDTM CT VS and
EG test terms and COSMoS Dataset Specializations, by program (no AI). Read-only on both sides. Companion of
lab_cdisc_match.py (same inputs, same text variants and lexicon columns; helpers imported from there).

Usage: python3 vs_eg_cdisc_match.py COLLECTIONS_DIR CDISC_FOR_ALL_DIR OUT_JSON

Rules (vs-eg-cdisc-links 1.0.0):
  Text: items of detail kind measurements.
  Context domain per detail: EG if the detail label or an Activity name says ECG / EKG / electrocardiogram; PE if it
    says physical / examination; else VS. Lookup order: the context domain first, then the other of VS / EG
    (PE: VS, then EG).
  Variants and normalisation as lab-cdisc-links 1.0.0, plus: "intervals" / "durations" at the end -> singular, hyphen
    between letters -> space ("PR-interval" -> "pr interval").
  Step 1, test term, first that hits:
    a) exact: a variant against the VSTEST (C67153) / VSTESTCD (C66741) or EGTEST (C71152) / EGTESTCD (C71153) term
       rows, CT columns first, then NCIt columns (as lab-cdisc-links 1.0.0).
    b) ECG mode: EG interval tests are split by mode (", Aggregate" / ", Single Beat" / ", Single Measurement");
       protocols do not state it. A variant that equals an EGTEST Submission Value without the mode (also without a
       trailing "Interval" / "Duration": "QT", "QTcF") -> the Aggregate test; the other modes are kept as
       alternatives. Always toReview.
    c) blood pressure: CDISC has SYSBP and DIABP, no blood pressure test. Text with "blood pressure" or "BP" and no
       exact hit -> SYSBP if it says only systolic, DIABP if only diastolic, else both (two links). Always toReview.
  A hit in VS while the context is EG (or in EG while VS) -> toReview (cross_domain). Heart rate in an ECG context
    gets EGHRMN as alternative.
  Step 2, Dataset Specialization: the VS / EG Specializations whose TESTCD row assigns the term. One -> chosen. More
    (VS standard vs _EXT, which differ only in the VSPOS list): positions stated in the item, detail label or
    position_or_condition, against VSPOS; if still more -> the standard one (rule standard-default; _EXT only adds
    rare positions; auto-acceptable, Kerstin 2026-12-07).
  Status: autoAccepted when the hit is step 1a in a CT column on the full text or the text without the parenthesis,
    one term code, not cross_domain, a non-full hit longer than 3 characters, and the Specialization is the only one,
    or was chosen by a stated position or by standard-default, or COSMoS has none (VS only: an EG term without a Specialization may be an
    older mode-less term such as QTCUNS beside QTCUNSAG / QTCUNSSB). Else toReview. No hit -> noMatch.
"""
import glob
import json
import re
import sys
from pathlib import Path

import pyoxigraph as ox

from lab_cdisc_match import CT_COLS, GRAPHS, LEXICON_RQ, LINKS_RQ, NCIT_COLS, PFX, norm, rows, sha256, variants

RULE_VERSION = "vs-eg-cdisc-links 1.0.0"
EXCEPTIONS = {}
DOMAINS = {"VS": {"test": "C67153", "testcd": "C66741"}, "EG": {"test": "C71152", "testcd": "C71153"}}
ORDER = {"VS": ["VS", "EG"], "EG": ["EG", "VS"], "PE": ["VS", "EG"]}
MODE = re.compile(r"^(.*), (Aggregate|Single Beat|Single Measurement)$")
POSITIONS = ["SEMI-RECUMBENT", "SITTING", "STANDING", "SUPINE", "PRONE"]
ALT_IN_EG = {"HR": "EGHRMN"}
GRID_RQ = PFX + """SELECT ?code ?vlm ?short ?pos WHERE {
  ?t ds:domain "{D}" ; ds:sdtm_variable "{D}TESTCD" ; ds:vlm_group_id ?vlm ; ds:short_name ?short ;
     dsl:assigned_term ?term . ?term ct:Code ?code .
  OPTIONAL { ?p ds:domain "{D}" ; ds:vlm_group_id ?vlm ; ds:sdtm_variable "{D}POS" .
             OPTIONAL { ?p ds:assigned_value ?p1 } OPTIONAL { ?p ds:value_list ?p2 } BIND(COALESCE(?p1, ?p2) AS ?pos) }
}"""
DETAILS_RQ = """PREFIX ct: <https://kerfors.github.io/doc-transcript/id/terms/>
SELECT ?ann ?label ?attrs ?item ?itext ?pos WHERE {
  ?ann ct:detailKind ct:DetailKind-measurements ; ct:label ?label ; ct:hasItem ?item . ?item ct:text ?itext ;
    ct:position ?pos .
  OPTIONAL { ?ann ct:attributesJson ?attrs }
}"""


def forms(v):
    out = [v]
    for f in (re.sub(r"(interval|duration)s$", r"\1", v), re.sub(r"(?<=[a-z])-(?=[a-z])", " ", v)):
        if f not in out:
            out.append(f)
    f = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", re.sub(r"(interval|duration)s$", r"\1", v))
    if f not in out:
        out.append(f)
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

    lex, tcd, testcd, test, bycd, grid, mode = {}, {}, {}, {}, {}, {}, {}
    for d, cl in DOMAINS.items():
        q = LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl["test"]}" "{cl["testcd"]}"')
        for r in rows(store, q):
            parts = (r["name"].split("|") if r["col"].startswith("NCIt")
                     else r["name"].split(";") if r["col"] == "CDISC Synonym(s)" else [r["name"]])
            for p in parts:
                if norm(p):
                    lex.setdefault(d, {}).setdefault(norm(p), set()).add((r["code"], r["col"]))
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl["testcd"]}"')):
            tcd[r["code"]] = r["term"]
            if r["col"] == "CDISC Submission Value":
                testcd[r["code"]] = r["name"]
                bycd[r["name"]] = r["code"]
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl["test"]}"')):
            if r["col"] == "CDISC Submission Value":
                test[r["code"]] = r["name"]
                m = MODE.match(r["name"])
                if d == "EG" and m:
                    b = norm(m.group(1))
                    for k in {b, re.sub(r" (interval|duration)$", "", b)}:
                        mode.setdefault(k, []).append((m.group(2), r["code"]))
        for r in rows(store, GRID_RQ.replace("{D}", d)):
            grid.setdefault(r["code"], []).append(r)

    def exact(d, t):
        for src, cols in (("ct", CT_COLS), ("ncit", NCIT_COLS)):
            for tier, v in variants(t):
                for f in forms(v):
                    hs = {h for h in lex[d].get(f, ()) if h[1] in cols}
                    if hs:
                        return f"{src}_{tier}", f, sorted({h[0] for h in hs}), sorted({h[1] for h in hs})
        return None

    def ecg_mode(t):
        for tier, v in variants(t):
            for f in forms(v):
                if f in mode:
                    ms = sorted(mode[f], key=lambda x: x[0] != "Aggregate")
                    return f"egmode_{tier}", f, [ms[0][1]], ["CDISC Submission Value"], [c for _, c in ms[1:]]
        return None

    def bp(t):
        n = norm(t)
        if not re.search(r"\bblood pressure\b|\bbp\b", n):
            return None
        sy, di = "systolic" in n, "diastolic" in n
        cds = ["SYSBP"] if sy and not di else ["DIABP"] if di and not sy else ["SYSBP", "DIABP"]
        return "bp_rule", n, [bycd[c] for c in cds], []

    out = {"rule_version": RULE_VERSION, "cdisc_for_all_pin": pin, "exceptions": EXCEPTIONS, "inputs": inputs,
           "protocols": []}
    for f in sorted(glob.glob(str(coll / "collections/*/protocols/*/aspects/rdf/*_activity_details.trig"))):
        pid = Path(f).name.split("_activity_details")[0]
        ps = ox.Store()
        ps.bulk_load(path=f, format=ox.RdfFormat.TRIG)
        for ff in glob.glob(str(Path(f).parents[2] / "soa-tables/rdf/*_facts.trig")):
            ps.bulk_load(path=ff, format=ox.RdfFormat.TRIG)
        acts = {}
        for r in rows(ps, LINKS_RQ):
            acts.setdefault(r["ann"], {})[r["act"]] = r["name"]
        dets = {}
        for r in rows(ps, DETAILS_RQ):
            d = dets.setdefault(r["ann"], {"label": r["label"], "items": {},
                                           "attrs": json.loads(r["attrs"]) if r["attrs"] else {}})
            d["items"][r["item"]] = (int(r["pos"]), r["itext"])
        links = []
        for ann in sorted(dets, key=lambda a: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", a)]):
            d = dets[ann]
            names = [n for n in acts.get(ann, {}).values() if n]
            ctx_text = " ".join([d["label"]] + names)
            ctx = ("EG" if re.search(r"\becg|\bekg|electrocardio", ctx_text, re.I)
                   else "PE" if re.search(r"physical|examination", ctx_text, re.I) else "VS")
            for target, (pos, text) in sorted(d["items"].items(), key=lambda x: x[1][0]):
                hit, dom, alts = None, None, []
                for dd in ORDER[ctx]:
                    hit = exact(dd, text)
                    if hit:
                        dom = dd
                        break
                if not hit:
                    h = ecg_mode(text)
                    if h:
                        hit, dom, alts = h[:4], "EG", h[4]
                if not hit:
                    hit = bp(text)
                    dom = "VS" if hit else None
                base = {"target": target, "detail": ann, "kind": "measurements", "panel": d["label"], "text": text,
                        "activities": sorted(acts.get(ann, {})), "activity_names": names, "context": ctx,
                        "protocol_states": {k: d["attrs"][k] for k in ("position_or_condition", "method", "units")
                                            if d["attrs"].get(k)}}
                if not hit:
                    links.append(dict(base, tier=None, matched=None, codes=[], cols=[], domain=None,
                                      status="noMatch"))
                    continue
                tier, v, codes, cols = hit
                cross = ctx in ("VS", "EG") and dom != ctx
                pair = tier == "bp_rule" and len(codes) == 2
                for c in (codes if pair else [codes[0]] if len(codes) == 1 else [None]):
                    ln = dict(base, tier=tier, matched=v, codes=[c] if pair else codes, cols=cols, domain=dom,
                              cross_domain=cross, pair=pair)
                    if c is None:
                        ln["status"] = "toReview"
                        links.append(ln)
                        continue
                    alt = list(alts)
                    if ctx == "EG" and dom == "VS" and testcd.get(c) in ALT_IN_EG:
                        alt.append(bycd[ALT_IN_EG[testcd[c]]])
                    ln.update({"code": c, "testcd": testcd.get(c), "test": test.get(c), "cdisc_term": tcd.get(c),
                               "alternatives": [{"code": a, "testcd": testcd.get(a), "cdisc_term": tcd.get(a)}
                                                for a in alt]})
                    cand = grid.get(c, [])
                    ln["candidates"] = [g["vlm"] for g in cand]
                    how = "single" if len(cand) == 1 else None
                    if len(cand) > 1:
                        said = " ".join([text, d["label"], d["attrs"].get("position_or_condition") or ""]).upper()
                        stated = [p for p in POSITIONS if re.search(r"\b" + p + r"\b", said)]
                        k = [g for g in cand if stated and all(p in (g["pos"] or "").split(";") for p in stated)]
                        if 0 < len(k) < len(cand):
                            cand, how = k, "position:" + "+".join(stated)
                        if len(cand) > 1:
                            cand, how = [g for g in cand if not g["vlm"].endswith("_EXT")], "standard-default"
                    ln["specialization"] = cand[0]["vlm"] if len(cand) == 1 else None
                    ln["specialization_rule"] = how
                    ln["left"] = [g["vlm"] for g in cand]
                    ln["status"] = status(ln)
                    links.append(ln)
        out["protocols"].append({"protocol_id": pid, "details_file": str(Path(f).relative_to(coll)),
                                 "details_sha256": sha256(f), "links": links})
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    n = [l for p in out["protocols"] for l in p["links"]]
    print(len(out["protocols"]), "protocols;", len(n), "link rows;",
          sum(1 for l in n if l["status"] == "autoAccepted"), "autoAccepted;",
          sum(1 for l in n if l["status"] == "toReview"), "toReview;",
          sum(1 for l in n if l["status"] == "noMatch"), "noMatch")


def status(ln):
    if len(ln["codes"]) != 1 or ln["matched"] in EXCEPTIONS or ln["cross_domain"]:
        return "toReview"
    if not ln["tier"].startswith("ct_") or ln["tier"] == "ct_paren":
        return "toReview"
    if not ln["tier"].endswith("_full") and len(ln["matched"]) <= 3:
        return "toReview"
    how = ln["specialization_rule"]
    if not ln["candidates"] and ln["domain"] == "EG":
        return "toReview"
    if how == "single" or not ln["candidates"] or (ln["specialization"] and (how.startswith("position:") or
                                                                         how == "standard-default")):
        return "autoAccepted"
    return "toReview"


if __name__ == "__main__":
    main()
