"""Lab links to CDISC, proposals for unmatched texts: a program step on other test domains, then an AI choice from a
program-made candidate list (closed world). Every proposal is toReview. Read-only on both sides.

Usage: python3 lab_cdisc_propose.py MATCH_JSON CDISC_FOR_ALL_DIR OUT_JSON

MATCH_JSON  lab_cdisc_match.py output; only its noMatch texts are used.
Steps (lab-cdisc-propose 1.0.0):
  1. program, other domains: the variants of lab-cdisc-links 1.0.0 against the MB (C120528 / C120527) and IS
     (C120526 / C120525) test term rows, CT columns first, then NCIt columns. One code -> proposal (rule
     otherDomain_<src>_<tier>).
  2. AI: the rest, grouped by (text, panel or label, specimen). Candidates = the 25 test codes of LB, MB, IS whose
     names (the 5 lexicon columns) are closest to a variant by character-trigram cosine. The model chooses one
     candidate code or none (none_reason); a code not in the list is dropped by the program.
Key: environment variable DOC_TRANSCRIPT_API_KEY.
"""
import collections
import hashlib
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import anthropic
import pyoxigraph as ox
from pydantic import BaseModel

from lab_cdisc_match import CT_COLS, GRAPHS, LEXICON_RQ, NCIT_COLS, norm, rows, sha256, variants

RULE_VERSION = "lab-cdisc-propose 1.0.0"
MODEL = "claude-opus-5-5"
EFFORT = "high"
HERE = Path(__file__).parent
PROMPT = HERE / "prompts" / "lab_cdisc_propose_v1.md"
DOMAINS = {"LB": ("C67154", "C65047"), "MB": ("C120528", "C120527"), "IS": ("C120526", "C120525")}
K = 25
BATCH = 20
DEF_RQ = """PREFIX ct: <https://kerfors.github.io/cdisc-for-all/def/sdtm-ct/SDTM%20Terminology#>
SELECT ?code ?def WHERE { ?t ct:Codelist%20Code ?cl ; ct:Code ?code ; ct:CDISC%20Definition ?def .
  VALUES ?cl { "C67154" "C120528" "C120526" } }"""


class RowAnswer(BaseModel):
    row_id: int
    choice: str
    none_reason: Literal["not_a_test", "study_specific", "several_tests", "no_candidate_fits"] | None
    confidence: Literal["high", "medium", "low"] | None
    reason: str


class Answer(BaseModel):
    rows: list[RowAnswer]


def trigrams(s):
    s = f"  {s} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


def main():
    m = json.load(open(sys.argv[1]))
    c4a, out_p = Path(sys.argv[2]), sys.argv[3]
    catalog = (c4a / "catalog.ttl").read_text()
    store = ox.Store()
    for g, f in GRAPHS.items():
        if sha256(c4a / f) not in catalog:
            raise SystemExit(f"{f}: sha256 not in catalog.ttl")
        store.bulk_load(path=str(c4a / f), format=ox.RdfFormat.TURTLE,
                        to_graph=ox.NamedNode(f"https://kerfors.github.io/cdisc-for-all/graph/{g}"))
    lex, names, info = {}, collections.defaultdict(set), {}
    for d, (cl_test, cl_cd) in DOMAINS.items():
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl_test}" "{cl_cd}"')):
            parts = (r["name"].split("|") if r["col"].startswith("NCIt")
                     else r["name"].split(";") if r["col"] == "CDISC Synonym(s)" else [r["name"]])
            for p in parts:
                if norm(p):
                    lex.setdefault(d, {}).setdefault(norm(p), set()).add((r["code"], r["col"]))
                    names[norm(p)].add((d, r["code"]))
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl_cd}"')):
            info.setdefault((d, r["code"]), {"domain": d, "code": r["code"]})["cdisc_term"] = r["term"]
            if r["col"] == "CDISC Submission Value":
                info[(d, r["code"])]["testcd"] = r["name"]
        for r in rows(store, LEXICON_RQ.replace('"C67154" "C65047"', f'"{cl_test}"')):
            if r["col"] == "CDISC Submission Value":
                info.setdefault((d, r["code"]), {"domain": d, "code": r["code"]})["test_name"] = r["name"]
    defs = {r["code"]: r["def"] for r in rows(store, DEF_RQ)}
    nl = list(names)
    nt = [trigrams(n) for n in nl]
    inv = collections.defaultdict(list)
    for i, t in enumerate(nt):
        for g in t:
            inv[g].append(i)

    def shortlist(text):
        best = {}
        for _, v in variants(text):
            q = trigrams(v)
            cnt = collections.Counter(i for g in q for i in inv.get(g, ()))
            for i, c in cnt.items():
                s = c / math.sqrt(len(q) * len(nt[i]))
                for key in names[nl[i]]:
                    if s > best.get(key, 0):
                        best[key] = s
        return [k for k, _ in sorted(best.items(), key=lambda x: -x[1])[:K]]

    def other_domain(text):
        for src, cols in (("ct", CT_COLS), ("ncit", NCIT_COLS)):
            for tier, v in variants(text):
                hs = {(d, c) for d in ("MB", "IS") for c, col in lex[d].get(v, ()) if col in cols}
                if hs:
                    return f"otherDomain_{src}_{tier}", v, sorted(hs)
        return None

    todo = [(p["protocol_id"], l) for p in m["protocols"] for l in p["links"] if l["status"] == "noMatch"]
    proposals, groups = [], {}
    for pid, l in todo:
        h = other_domain(l["text"])
        if h and len(h[2]) == 1:
            d, c = h[2][0]
            proposals.append({"protocol_id": pid, "target": l["target"], "text": l["text"], "rule": h[0],
                              "matched": h[1], **info[(d, c)], "status": "toReview"})
            continue
        key = (l["text"], l["panel"], l["protocol_states"].get("specimen"))
        groups.setdefault(key, []).append((pid, l))
    ai_rows = []
    for i, (key, ls) in enumerate(groups.items()):
        l = ls[0][1]
        cands = [dict(info[k], definition=(defs.get(k[1]) or "")[:240]) for k in shortlist(l["text"])]
        for c in cands:
            c.pop("cdisc_term", None)
        ai_rows.append({"row_id": i, "text": l["text"], "panel_or_label": l["panel"], "kind": l["kind"],
                        "activities": "; ".join(sorted({n for _, x in ls for n in x["activity_names"]})) or None,
                        "protocol_states": l["protocol_states"], "candidates": cands})
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    system = PROMPT.read_text()

    def run(batch):
        user = "ROWS\n" + json.dumps(batch, indent=1, ensure_ascii=False)
        resp = client.messages.parse(model=MODEL, max_tokens=16000, system=system, output_config={"effort": EFFORT},
                                     messages=[{"role": "user", "content": user}], output_format=Answer)
        if resp.stop_reason != "end_turn" or resp.parsed_output is None:
            return {"error": resp.stop_reason, "row_ids": [r["row_id"] for r in batch]}
        return {"request_id": resp._request_id, "served_by": resp.model, "usage": resp.usage.to_dict(),
                "input_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest(),
                "rows": [r.model_dump() for r in resp.parsed_output.rows]}

    batches = [ai_rows[i:i + BATCH] for i in range(0, len(ai_rows), BATCH)]
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(run, batches))
    answers, dropped = {}, 0
    for b in results:
        for r in b.get("rows", []):
            if not 0 <= r["row_id"] < len(ai_rows) or r["row_id"] in answers:
                continue
            allowed = {c["code"]: c for c in ai_rows[r["row_id"]]["candidates"]}
            if r["choice"] != "none" and r["choice"] not in allowed:
                dropped += 1
                continue
            answers[r["row_id"]] = dict(r, request_id=b["request_id"])
    keys = list(groups)
    ai_out = []
    for rid, a in sorted(answers.items()):
        key = keys[rid]
        chosen = next((c for c in ai_rows[rid]["candidates"] if c["code"] == a["choice"]), None)
        for pid, l in groups[key]:
            rec = {"protocol_id": pid, "target": l["target"], "text": l["text"], "panel": l["panel"],
                   "choice": a["choice"], "none_reason": a["none_reason"], "confidence": a["confidence"],
                   "reason": a["reason"], "request_id": a["request_id"], "candidates_n": len(ai_rows[rid]["candidates"])}
            if chosen:
                rec.update({k: chosen.get(k) for k in ("domain", "code", "testcd", "test_name")})
                rec["cdisc_term"] = info[(chosen["domain"], chosen["code"])]["cdisc_term"]
                rec["status"] = "toReview"
            ai_out.append(rec)
    out = {"rule_version": RULE_VERSION, "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)), "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "match_sha256": sha256(sys.argv[1]), "candidates_k": K,
           "requests": [{k: b.get(k) for k in ("request_id", "served_by", "usage", "input_sha256", "error")}
                        for b in results],
           "unmatched_rows": len(todo), "program_proposals": proposals, "ai_groups": len(ai_rows),
           "ai_answered": len(answers), "ai_dropped_not_in_list": dropped, "ai_rows": ai_rows, "ai": ai_out}
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(len(todo), "unmatched rows;", len(proposals), "program proposals;", len(ai_rows), "AI groups;",
          len(answers), "answered;", dropped, "dropped;", sum(1 for b in results if "error" in b), "failed batches")


if __name__ == "__main__":
    main()
