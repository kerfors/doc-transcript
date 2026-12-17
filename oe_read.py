"""Objectives and endpoints, step 2: AI reads each O/E printing; program checks every line and auto-accepts by rule.

The model gets one printing at a time (units with local ids, text and printed context, see oe_inputs.py) and answers
levels, objectives and endpoints: verbatim label, the units that print it, and the parent printed above it (objective
-> level, endpoint -> objective, or -> level when printed apart, level -> level when printed inside it); for objectives and endpoints also the role words,
the printed words that say what it is ("Outcome Measures:", "Endpoints"), and their unit: which header governs a
cell is a reading of the layout, so the reader gives it. It never sees or writes IRIs.

Program checks (failed = finding, not written): units exist and are in this printing; the label is words of the cited
units (normalised containment, in printed order); the parent exists and has the right kind. Role words are kept only
when they are words of their unit in this printing (role_ok); a failed role check drops the role, not the line.
Auto-accept rules (review by exception; a line is auto-accepted only when every rule for its kind holds):
  - whole unit: one unit, and the label is its whole text (leaving out marker, bullet, number, colon);
  - level: whole unit, and the unit is a heading, a band label (CellGroup), a header row cell or a row group cell;
    and not printed under another level (a nested level goes to the AI check);
  - objective: whole unit; role by layout: its column header says objective, or (outside tables) its section heading
    or list lead says objective; parent: the level whose first unit is the nearest level unit printed above it ("" when
    none is printed above);
  - endpoint: whole unit; role by layout: its column header says endpoint / outcome / measure, or its list lead is
    the unit of its objective; parent: the objective is the only objective printed in the same table row, or the
    objective's unit is the list lead of the endpoint's list.
  - objective and endpoint also: the reader's role words are printed where the rule looks (the cell's column
    header text, or the section heading / list lead).
Lines that pass the checks but not the rules get "verify" for the independent AI check (oe_verify.py).

Usage: python3 oe_read.py INPUTS_JSON OUT_JSON
       python3 oe_read.py --recheck INPUTS_JSON OUT_JSON   (program checks again on the stored answers, no AI)
"""
import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import anthropic
from pydantic import BaseModel

from section_link import strict
from tree_read import found_in, norm

MODEL = "claude-opus-5-5"
EFFORT = "high"
HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompts" / "oe_read_v2.md"
SHOWN = ("id", "page", "type", "text", "number", "section", "list_lead", "row", "column", "column_header",
         "header_row", "has_parts")
MARKER = re.compile(r"^\s*(?:[•▪◦o\-−–]|\(?\d{1,2}[.)]|\(?[a-z][.)]|\(?[ivx]{1,4}[.)])\s+", re.I)
OBJ = re.compile(r"objective", re.I)
END = re.compile(r"endpoint|outcome|measure", re.I)


class Level(BaseModel):
    id: str
    label: str
    units: list[str]
    level: str


class Objective(BaseModel):
    id: str
    label: str
    units: list[str]
    level: str
    role_words: str
    role_unit: str


class Endpoint(BaseModel):
    id: str
    label: str
    units: list[str]
    objective: str
    level: str
    role_words: str
    role_unit: str


class Answer(BaseModel):
    levels: list[Level]
    objectives: list[Objective]
    endpoints: list[Endpoint]
    reason: str


def whole(label, u):
    t = u["text"]
    return norm(label) == norm(t) or norm(label) == norm(MARKER.sub("", t))


def check(pr, ans, units):
    """Checks and auto rules for one printing's answer; returns lines."""
    mine = set(pr["units"])
    idx = {uid: k for k, uid in enumerate(pr["units"])}
    lv = {x.id: x for x in ans.levels}
    ob = {x.id: x for x in ans.objectives}
    lines = []

    def base(kind, x):
        ok_units = bool(x.units) and all(u in mine for u in x.units)
        txt = " ".join(units[u]["text"] for u in x.units if u in units)
        r = {"kind": kind, "id": x.id, "label": x.label, "units": x.units,
             "elements": [units[u]["element"] for u in x.units if u in units],
             "units_ok": ok_units, "label_found": ok_units and found_in(x.label, txt)}
        r["whole"] = r["label_found"] and len(x.units) == 1 and whole(x.label, units[x.units[0]])
        if kind != "level":
            r["role_words"], r["role_unit"] = x.role_words, x.role_unit
            r["role_ok"] = bool(x.role_words) and x.role_unit in mine and found_in(x.role_words,
                                                                                    units[x.role_unit]["text"])
        return r

    def role_agrees(r, u):
        """The reader's role words are printed where the layout rule looks (column header, or section / list lead)."""
        src = u.get("column_header", "") if u.get("row") else f"{u.get('section', '')} | {u.get('list_lead_text', '')}"
        return r["role_ok"] and found_in(r["role_words"], src)

    level_first = sorted((idx[x.units[0]], x.id) for x in ans.levels if x.units and x.units[0] in idx)

    def nearest_level(first_uid):
        above = [lid for k, lid in level_first if k < idx[first_uid]]
        return above[-1] if above else ""

    for x in ans.levels:
        r = base("level", x)
        r["parent"] = x.level
        # a parent level must be another level whose first unit is printed above this one
        r["parent_ok"] = x.level == "" or (x.level in lv and x.level != x.id and r["units_ok"] and bool(lv[x.level].units)
                                           and lv[x.level].units[0] in idx and idx[lv[x.level].units[0]] < idx[x.units[0]])
        u = units.get(x.units[0]) if x.units else None
        laid = u is not None and (u["type"].startswith("Section") or "CellGroup" in u["type"] or u.get("header_row")
                                  or "RowGroup" in u["type"])
        r["auto_by"] = "level printed as heading, band or header" if r["whole"] and laid and not x.level else ""
        lines.append(r)
    obj_rows = {}
    for x in ans.objectives:
        for u in x.units:
            if u in units and units[u].get("row"):
                obj_rows.setdefault(units[u]["row"], set()).add(x.id)
    for x in ans.objectives:
        r = base("objective", x)
        r["parent"] = x.level
        r["parent_ok"] = x.level == "" or x.level in lv
        u = units.get(x.units[0]) if x.units else None
        why = ""
        if r["units_ok"] and r["label_found"] and r["parent_ok"] and r["whole"]:
            if u.get("row"):
                role = bool(OBJ.search(u.get("column_header", ""))) and not END.search(u.get("column_header", ""))
            else:
                role = bool(OBJ.search(u.get("section", "")) or OBJ.search(u.get("list_lead_text", "")))
            if role and role_agrees(r, u) and x.level == nearest_level(x.units[0]):
                why = "objective by layout, under the nearest level above"
        r["auto_by"] = why
        lines.append(r)
    for x in ans.endpoints:
        r = base("endpoint", x)
        r["parent"] = x.objective or x.level
        r["parent_ok"] = (x.objective in ob and x.level == "") or (x.objective == "" and (x.level == "" or x.level in lv))
        u = units.get(x.units[0]) if x.units else None
        why = ""
        if r["units_ok"] and r["label_found"] and r["parent_ok"] and r["whole"] and x.objective:
            o = ob[x.objective]
            same_row = bool(u.get("row")) and obj_rows.get(u["row"]) == {x.objective}
            led = u.get("list_lead_element") is not None and o.units and \
                units[o.units[0]]["element"] == u.get("list_lead_element")
            role = bool(END.search(u.get("column_header", ""))) if u.get("row") else led
            if role and role_agrees(r, u) and same_row:
                why = "endpoint by column header, only objective in the row"
            elif role and role_agrees(r, u) and led:
                why = "endpoint list led by its objective"
        r["auto_by"] = why
        lines.append(r)
    for r in lines:
        ok = r["units_ok"] and r["label_found"] and r["parent_ok"]
        r["check"] = "pass" if ok else "fail"
        r["status"] = ("auto-accepted" if r["auto_by"] else "toReview") if ok else "finding"
        r["verify"] = "not by rule" if ok and not r["auto_by"] else ""
    cited = {u for r in lines for u in r["units"]}
    not_read = [uid for uid in pr["units"] if uid not in cited and units[uid].get("column_header")
                and END.search(units[uid]["column_header"]) and not units[uid].get("has_parts")]
    return lines, not_read


def recheck(in_p, out_p):
    d = json.loads(Path(in_p).read_text())
    units = {u["id"]: u for u in d["units"]}
    prs = {p["id"]: p for p in d["printings"]}
    out = json.loads(Path(out_p).read_text())
    for p in out["printings"]:
        ans = Answer.model_validate(p["answer"])
        p["lines"], p["endpoint_units_not_read"] = check(prs[p["printing"]], ans, units)
    out["inputs_sha256"] = hashlib.sha256(Path(in_p).read_bytes()).hexdigest()
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


def main():
    if sys.argv[1] == "--recheck":
        recheck(sys.argv[2], sys.argv[3])
        return
    in_p, out_p = sys.argv[1:3]
    d = json.loads(Path(in_p).read_text())
    units = {u["id"]: u for u in d["units"]}
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    out = {"protocol_id": d["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "inputs_sha256": hashlib.sha256(Path(in_p).read_bytes()).hexdigest(),
           "inputs_rule_version": d["rule_version"],
           "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "requests": [], "printings": []}
    for pr in d["printings"]:
        shown = [{k: units[u][k] for k in SHOWN if k in units[u]} for u in pr["units"]]
        user = f"PRINTING {pr['id']}: {pr['heading']}\n\nUNITS\n" + json.dumps(shown, indent=0, ensure_ascii=False)
        with client.messages.stream(model=MODEL, max_tokens=64000, system=PROMPT.read_text(),
                                    output_config={"effort": EFFORT, "format": {
                                        "type": "json_schema", "schema": strict(Answer.model_json_schema())}},
                                    messages=[{"role": "user", "content": user}]) as st:
            resp = st.get_final_message()
        if resp.stop_reason != "end_turn":
            raise SystemExit(f"{pr['id']}: stop {resp.stop_reason}")
        ans = Answer.model_validate_json("".join(b.text for b in resp.content if b.type == "text"))
        out["requests"].append({"printing": pr["id"], "served_by": resp.model, "request_id": resp.id,
                                "input_sha256": hashlib.sha256(user.encode()).hexdigest(),
                                "usage": resp.usage.to_dict()})
        lines, not_read = check(pr, ans, units)
        out["printings"].append({"printing": pr["id"], "answer": ans.model_dump(), "lines": lines,
                                 "endpoint_units_not_read": not_read})
        print(d["protocol_id"], pr["id"], "usage", resp.usage.input_tokens, resp.usage.output_tokens, flush=True)
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
