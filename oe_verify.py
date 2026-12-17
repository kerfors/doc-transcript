"""Objectives and endpoints, step 2b: independent AI check of the lines that passed the program checks but no rule.

Each such line is shown with its claim (level / objective / endpoint), its label, the parent it claims and the printed
passage: its units and the units printed around it (same table row, or same section), with their printed context.
The model never sees the first reader's reasons. Answer per line: confirm or reject, with a reason. oe_write.py gives
confirmed lines ct:ReviewStatus-aiConfirmed; rejected lines stay toReview, with the reason in the review sheet.

Usage: python3 oe_verify.py INPUTS_JSON READ_JSON OUT_JSON [CHUNK]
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

from section_link import strict

MODEL = "claude-opus-5-5"
EFFORT = "high"
HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompts" / "oe_check_v2.md"
SHOWN = ("id", "page", "type", "text", "section", "list_lead_text", "row", "column", "column_header", "header_row")


class Verdict(BaseModel):
    id: str
    verdict: Literal["confirm", "reject"]
    reason: str


class Answer(BaseModel):
    lines: list[Verdict]


def candidates(d, rd):
    units = {u["id"]: u for u in d["units"]}
    prs = {p["id"]: p for p in d["printings"]}
    lines = []
    for p in rd["printings"]:
        order = prs[p["printing"]]["units"]
        by_id = {(r["kind"], r["id"]): r for r in p["lines"]}
        labels = {r["id"]: r["label"] for r in p["lines"]}
        for r in p["lines"]:
            if not r.get("verify"):
                continue
            own = [u for u in r["units"] if u in units]
            rows = {units[u].get("row") for u in own} - {None}
            secs = {units[u].get("section") for u in own if not units[u].get("row")} - {None}
            k = [order.index(u) for u in own]
            near = set(order[max(0, min(k) - 8):max(k) + 9])
            around = [u for u in order if (units[u].get("row") in rows) or
                      (u in near and (units[u].get("section") in secs or units[u]["type"].startswith("Section")))]
            ru = r.get("role_unit", "")
            if ru in units and ru not in around:
                around = sorted(around + [ru], key=order.index) if ru in order else around + [ru]
            if r["kind"] == "endpoint":
                parent = {"kind": "objective" if r["parent"].startswith("O") else ("level" if r["parent"] else ""),
                          "label": labels.get(r["parent"], "")}
            elif r["kind"] == "objective":
                parent = {"kind": "level" if r["parent"] else "", "label": labels.get(r["parent"], "")}
            else:
                parent = {"kind": "level" if r["parent"] else "", "label": labels.get(r["parent"], "")}
            lines.append({"id": f"{p['printing']}|{r['id']}", "claim": r["kind"], "label": r["label"],
                          "parent": parent, "label_units": own,
                          "role": {"words": r.get("role_words", ""), "unit": r.get("role_unit", "")},
                          "passage": [{k2: units[u][k2] for k2 in SHOWN if k2 in units[u]} for u in around]})
            assert (r["kind"], r["id"]) in by_id
    return lines


def main():
    in_p, read_p, out_p = sys.argv[1:4]
    chunk = int(sys.argv[4]) if len(sys.argv) > 4 else 20
    d = json.loads(Path(in_p).read_text())
    rd = json.loads(Path(read_p).read_text())
    lines = candidates(d, rd)
    out = {"protocol_id": d["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "read_sha256": hashlib.sha256(Path(read_p).read_bytes()).hexdigest(),
           "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "requests": [], "verdicts": {}}
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    for i in range(0, len(lines), chunk):
        part = lines[i:i + chunk]
        user = "LINES\n" + json.dumps(part, indent=1, ensure_ascii=False)
        with client.messages.stream(model=MODEL, max_tokens=32000, system=PROMPT.read_text(),
                                    output_config={"effort": EFFORT, "format": {
                                        "type": "json_schema", "schema": strict(Answer.model_json_schema())}},
                                    messages=[{"role": "user", "content": user}]) as st:
            resp = st.get_final_message()
        if resp.stop_reason != "end_turn":
            raise SystemExit(f"chunk {i}: stop {resp.stop_reason}")
        ans = Answer.model_validate_json("".join(b.text for b in resp.content if b.type == "text"))
        given = {x["id"] for x in part}
        if {v.id for v in ans.lines} != given or len(ans.lines) != len(part):
            raise SystemExit(f"chunk {i}: answered ids differ from given ids")
        out["requests"].append({"lines": sorted(given), "served_by": resp.model, "request_id": resp.id,
                                "input_sha256": hashlib.sha256(user.encode()).hexdigest(),
                                "usage": resp.usage.to_dict()})
        for v in ans.lines:
            out["verdicts"][v.id] = {"verdict": v.verdict, "reason": v.reason}
        print(d["protocol_id"], "chunk", i, "usage", resp.usage.input_tokens, resp.usage.output_tokens, flush=True)
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
