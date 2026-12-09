"""Section links, step 2: AI verdicts on the program candidates and AI additions, checked by program.

One request per section kind (eligibility criteria, objectives/endpoints, safety text). The model gets the units as
text with local ids (u1, ...), the SoA Activities with ids (xact-NNN) and their published detail items, and the
candidates. It answers confirm/reject per candidate and adds missed links, each with scope (measure/mention), a quote
and a basis. It never sees or writes IRIs. Program checks: unit and Activity ids exist; the quote is found in the unit
text (normalised); every candidate has a verdict. Auto-accept: a program candidate (name or item) confirmed by the AI
with its quote found. AI additions go to review; AI rejections make no link.

Usage: python3 section_link.py CANDIDATES_JSON CONSOLIDATED_JSON VIEW_JSON OUT_JSON
"""
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
EFFORT = "high"
HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompts" / "section_link_v1.md"
KIND_TEXT = {"eligibility_criterion": "eligibility criteria", "objective_endpoint": "objectives and endpoints",
             "safety_passage": "safety text"}


class Verdict(BaseModel):
    xact_id: str
    verdict: Literal["confirm", "reject", "add"]
    scope: Literal["measure", "mention"]
    basis: Literal["activity name", "detail item", "clinical knowledge"]
    quote: str
    reason: str


class UnitAnswer(BaseModel):
    unit: str
    links: list[Verdict]


class Answer(BaseModel):
    units: list[UnitAnswer]


def strict(schema):
    """JSON schema of the pydantic answer with additionalProperties false on every object (structured outputs)."""
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            schema["additionalProperties"] = False
        for v in schema.values():
            strict(v)
    elif isinstance(schema, list):
        for v in schema:
            strict(v)
    return schema


def norm(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())


def main():
    cand_p, cons_p, view_p, out_p = sys.argv[1:5]
    cd = json.loads(Path(cand_p).read_text())
    cons = json.loads(Path(cons_p).read_text())
    view = json.loads(Path(view_p).read_text())
    items = {}
    for r in view["rows"]:
        if r["kind"] == "activity" and r["status"] != "rejected":
            for l in r["links"]:
                e = view["entries"][l["entry_id"]]
                its = [it["item"] for it in e.get("items", [])]
                if l["scope"] == "items":
                    its = [its[k - 1] for k in l["items"] if 1 <= k <= len(its)]
                items.setdefault(r["xact_id"], [])
                items[r["xact_id"]] += [i for i in its if i not in items[r["xact_id"]]]
    acts = [{"id": a["xact_id"], "name": a["activity_name"], "parent": a["parent_name"],
             "detail_items": items.get(a["xact_id"], [])[:80]}
            for a in cons["unified_activities"] if not a.get("is_section_header")]
    act_ids = {a["id"]: a for a in acts}
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    out = {"protocol_id": cd["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "candidates_sha256": hashlib.sha256(Path(cand_p).read_bytes()).hexdigest(),
           "candidates_rule_version": cd["rule_version"],
           "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "requests": [], "units": []}
    for kind in KIND_TEXT:
        units = []
        for s in cd["sections"]:
            if s["kind"] != kind:
                continue
            head = " ".join(x for x in (s["identifier"], s["numbered_title"]) if x)
            if s["title"] != s["numbered_title"]:
                head += f" / {s['title']}"
            for u in s["units"]:
                units.append({**u, "section": s["section"], "heading": head})
        if not units:
            continue
        local = {f"u{i}": u for i, u in enumerate(units, start=1)}
        shown = [{"id": k, "page": u["page"], "heading": u["heading"], "text": u["text"],
                  "candidates": [{"xact_id": c["xact_id"], "by": c["by"], "matched": c["matched"]}
                                 for c in u["candidates"]]} for k, u in local.items()]
        user = (f"SECTION KIND\n{KIND_TEXT[kind]}\n\nACTIVITIES\n" + json.dumps(acts, indent=1, ensure_ascii=False) +
                "\n\nUNITS\n" + json.dumps(shown, indent=1, ensure_ascii=False))
        with client.messages.stream(model=MODEL, max_tokens=64000, system=PROMPT.read_text(),
                                    output_config={"effort": EFFORT, "format": {
                                        "type": "json_schema", "schema": strict(Answer.model_json_schema())}},
                                    messages=[{"role": "user", "content": user}]) as st:
            resp = st.get_final_message()
        if resp.stop_reason != "end_turn":
            raise SystemExit(f"{kind}: stop {resp.stop_reason}")
        ans = Answer.model_validate_json("".join(b.text for b in resp.content if b.type == "text"))
        out["requests"].append({"kind": kind, "served_by": resp.model, "request_id": resp.id,
                                "input_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest(),
                                "usage": resp.usage.to_dict(), "units_sent": len(local)})
        answered = {}
        for ua in ans.units:
            answered.setdefault(ua.unit, []).extend(ua.links)
        for k, u in local.items():
            verdicts = answered.pop(k, [])
            cands = {c["xact_id"]: c for c in u["candidates"]}
            links = []
            for v in verdicts:
                d = v.model_dump()
                c = cands.get(v.xact_id)
                d["candidate_by"] = c["by"] if c else None
                d["id_ok"] = v.xact_id in act_ids
                d["activity_name"] = act_ids[v.xact_id]["name"] if d["id_ok"] else None
                d["verdict_ok"] = (v.verdict == "add") == (c is None)
                d["quote_found"] = bool(norm(v.quote)) and norm(v.quote) in norm(u["text"])
                d["auto_accept"] = d["id_ok"] and d["verdict_ok"] and d["quote_found"] and v.verdict == "confirm"
                links.append(d)
            judged = {v.xact_id for v in verdicts}
            missing = [x for x in cands if x not in judged]
            if links or missing:
                out["units"].append({"kind": kind, "unit": k, "element": u["element"], "type": u["type"],
                                     "page": u["page"], "section": u["section"], "heading": u["heading"],
                                     "text": u["text"], "links": links, "candidates_without_verdict": missing})
        for k in answered:
            out["units"].append({"kind": kind, "unit": k, "error": "unknown unit id"})
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
