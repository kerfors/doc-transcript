"""Activity details, step 2: AI proposal of links for the entries the program could not link, checked by program.

Usage: python3 activity_link.py ALIGN_JSON CONSOLIDATED_JSON OUT_JSON

Only entries without a program link are sent. A link has a scope: the whole entry, or listed items (analytes) for a
single-test activity. Program checks: ids and item numbers exist; the basis text is found verbatim (normalised) in
the input.
"""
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
PROMPT = HERE / "prompts" / "activity_link_v1.md"


class Link(BaseModel):
    xact_id: str
    scope: Literal["whole", "items"]
    items: list[int]
    basis: Literal["activity name", "item name", "SoA note", "detail quote"]
    basis_text: str


class DetailAnswer(BaseModel):
    detail_id: str
    links: list[Link]
    no_activity_kind: Literal["", "conditional", "eligibility only", "not scheduled in the SoA", "unsure"]
    reason: str


class Answer(BaseModel):
    details: list[DetailAnswer]


def norm(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())


def main():
    align_p, cons_p, out_p = sys.argv[1:4]
    al = json.loads(Path(align_p).read_text())
    cons = json.loads(Path(cons_p).read_text())
    notes = {}
    for a in cons["unified_annotations"]:
        for x in a["referenced_xacts"]:
            notes.setdefault(x, []).append(a["annotation_text"])
    acts = [{"id": a["xact_id"], "name": a["activity_name"], "parent": a["parent_name"],
             "section_header": a["is_section_header"], "soa_notes": notes.get(a["xact_id"], [])}
            for a in cons["unified_activities"]]
    todo = [e for e in al["entries"] if not e["program_links"] and e["kind"] != "cross_references"]
    details = [{"id": e["entry_id"], "kind": e["kind"], "label": e["label"],
                "items": {str(k): it["item"] for k, it in enumerate(e["items"], start=1)},
                "attributes": {k: v for k, v in e["attrs"].items() if v not in (None, "", [])},
                "pages": e["pages"], "quotes": [q["quote"] for q in e["quotes"]]} for e in todo]
    user = ("ACTIVITIES\n" + json.dumps(acts, indent=1, ensure_ascii=False) +
            "\n\nDETAILS\n" + json.dumps(details, indent=1, ensure_ascii=False))
    out = {"protocol_id": al["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "input_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest(),
           "align_sha256": hashlib.sha256(Path(align_p).read_bytes()).hexdigest(), "details": []}
    if not todo:
        Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
        return
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    resp = client.messages.parse(model=MODEL, max_tokens=16000, system=PROMPT.read_text(),
                                 output_config={"effort": EFFORT},
                                 messages=[{"role": "user", "content": user}], output_format=Answer)
    if resp.stop_reason != "end_turn" or resp.parsed_output is None:
        raise SystemExit(f"no parsed output: {resp.stop_reason}")
    out.update({"served_by": resp.model, "request_id": resp._request_id, "usage": resp.usage.to_dict()})
    act_ids = {a["id"]: a for a in acts}
    input_norm = norm(user)
    by_id = {d.detail_id: d for d in resp.parsed_output.details}
    for e in todo:
        a = by_id.get(e["entry_id"])
        if a is None:
            out["details"].append({"entry_id": e["entry_id"], "error": "no answer"})
            continue
        links = []
        for l in a.links:
            d = l.model_dump()
            d["id_ok"] = l.xact_id in act_ids
            d["items_ok"] = l.scope == "whole" or (bool(l.items) and all(1 <= k <= len(e["items"]) for k in l.items))
            d["activity_name"] = act_ids[l.xact_id]["name"] if d["id_ok"] else None
            d["basis_found"] = bool(norm(l.basis_text)) and norm(l.basis_text) in input_norm
            links.append(d)
        out["details"].append({"entry_id": e["entry_id"], "links": links, "no_activity_kind": a.no_activity_kind,
                               "reason": a.reason})
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
