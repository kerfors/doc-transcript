"""Activity test trees, step 2: AI reads the tree per Activity; program checks every node and qualification.

The model gets the Activities (names, entries with detail item refs, SoA footnote ids), the units (local ids, text,
printed context) and the SoA footnotes. It answers nodes (group/test, parent, verbatim label, unit, detail item ref)
and qualifications (kind, verbatim quote, unit, applies_to). It never sees or writes IRIs.

Program checks: ids exist; label and quote are words of the cited unit (normalised containment); parent exists and is
a group; detail item ref belongs to this Activity. Auto-accept (review by exception):
  - test: label found, and either it is the Activity's detail item (ref given, and the item text is in the label or
    the label in the item text) printed as a list item, labelled item or table cell, or as the whole text of its
    unit, or the unit is an SoA footnote soa-tables attaches to this Activity;
  - group: label found, and printed above its tests by layout: the group's unit is the list lead, column header,
    column group or section heading of at least one child test unit, or it is the label of an entry linked to the
    Activity;
  - qualification: quote found, kind not "other", and one of: applies_to "activity" and the unit is an SoA footnote
    attached to this Activity; the quote is printed in the same unit as the label of the node it applies to.
    A quote that is only in a quote of a linked entry goes to review: the earlier reading accepted the passage, not
    the kind or the node the quote is given to.
Everything else that passes the checks goes to review; failed checks are findings (not written).
A line that goes to review only because of these stricter rules gets "verify" (why), for the independent AI check
(tree_verify.py): a detail item test printed inside running text; a qualification of kind "other" printed with its
node or in an SoA footnote of this Activity; a qualification found in a quote of a linked entry.

Usage: python3 tree_read.py INPUTS_JSON OUT_JSON [CHUNK]
       python3 tree_read.py --recheck INPUTS_JSON OUT_JSON   (program checks again on the stored answers, no AI)
       python3 tree_read.py --reread XACT[,XACT...] INPUTS_JSON STORED_READ_JSON OUT_JSON
           (AI reads only the named Activities, eg after a reviewer link changed their details; the other trees are
           the stored answers, checked again; the stored requests stay in the PROV, "reread" names what was read)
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
PROMPT = HERE / "prompts" / "activity_tree_v1.md"


class Node(BaseModel):
    id: str
    kind: Literal["group", "test"]
    parent: str
    label: str
    unit: str
    detail_item: str


class Qual(BaseModel):
    applies_to: str
    kind: Literal["specimen", "preparation", "timing", "condition", "performed_by", "method", "optional", "other"]
    quote: str
    unit: str
    reason: str


class Tree(BaseModel):
    xact_id: str
    nodes: list[Node]
    qualifications: list[Qual]
    no_tests_reason: str
    reason: str


class Answer(BaseModel):
    activities: list[Tree]


TEST_UNIT_TYPES = {"ListItem", "LabelledItem", "TableCell"}


def norm(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())


def recheck(in_p, out_p):
    d = json.loads(Path(in_p).read_text())
    units = {u["id"]: u for u in d["units"]}
    fns = {f["id"]: f for f in d["footnotes"]}
    acts = {a["xact_id"]: a for a in d["activities"]}
    out = json.loads(Path(out_p).read_text())
    trees = []
    for t in out["trees"]:
        if "error" in t:
            trees.append(t)
            continue
        tree = Tree(xact_id=t["xact_id"], no_tests_reason=t["no_tests_reason"], reason=t["reason"],
                    nodes=[Node(**{k: n[k] for k in Node.model_fields}) for n in t["nodes"]],
                    qualifications=[Qual(**{k: q[k] for k in Qual.model_fields}) for q in t["qualifications"]])
        trees.append(check(acts[t["xact_id"]], tree, units, fns))
    out["trees"] = trees
    out["inputs_sha256"] = hashlib.sha256(Path(in_p).read_bytes()).hexdigest()
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


def main():
    if sys.argv[1] == "--recheck":
        recheck(sys.argv[2], sys.argv[3])
        return
    only, stored_p = None, None
    if sys.argv[1] == "--reread":
        only = sys.argv[2].split(",")
        in_p, stored_p, out_p = sys.argv[3:6]
        chunk = 8
    else:
        in_p, out_p = sys.argv[1:3]
        chunk = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    d = json.loads(Path(in_p).read_text())
    units = {u["id"]: u for u in d["units"]}
    fns = {f["id"]: f for f in d["footnotes"]}
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    out = {"protocol_id": d["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "inputs_sha256": hashlib.sha256(Path(in_p).read_bytes()).hexdigest(),
           "inputs_rule_version": d["rule_version"],
           "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "requests": [], "trees": []}
    shown_units = [{k: u[k] for k in ("id", "page", "type", "text", "section", "list_lead", "column_header",
                                      "column_group") if k in u} for u in d["units"]]
    shown_fns = [{"id": f["id"], "text": f["text"]} for f in d["footnotes"]]
    acts = d["activities"]
    if only:
        assert set(only) <= {a["xact_id"] for a in acts}, only
        acts = [a for a in acts if a["xact_id"] in only]
    for i in range(0, len(acts), chunk):
        part = acts[i:i + chunk]
        shown = [{"id": a["xact_id"], "name": a["name"],
                  "entries": [{"entry": e["entry"], "kind": e["kind"], "label": e["label"], "attrs": e["attrs"],
                               "items": e["items"]} for e in a["entries"]],
                  "soa_footnotes": a["soa_footnotes"]} for a in part]
        user = ("ACTIVITIES\n" + json.dumps(shown, indent=1, ensure_ascii=False) +
                "\n\nUNITS\n" + json.dumps(shown_units, indent=0, ensure_ascii=False) +
                "\n\nFOOTNOTES\n" + json.dumps(shown_fns, indent=0, ensure_ascii=False))
        with client.messages.stream(model=MODEL, max_tokens=64000, system=PROMPT.read_text(),
                                    output_config={"effort": EFFORT, "format": {
                                        "type": "json_schema", "schema": strict(Answer.model_json_schema())}},
                                    messages=[{"role": "user", "content": user}]) as st:
            resp = st.get_final_message()
        if resp.stop_reason != "end_turn":
            raise SystemExit(f"chunk {i}: stop {resp.stop_reason}")
        ans = Answer.model_validate_json("".join(b.text for b in resp.content if b.type == "text"))
        out["requests"].append({"activities": [a["xact_id"] for a in part], "served_by": resp.model,
                                "request_id": resp.id, "input_sha256": hashlib.sha256(user.encode()).hexdigest(),
                                "usage": resp.usage.to_dict()})
        given = {a["xact_id"]: a for a in part}
        for t in ans.activities:
            a = given.pop(t.xact_id, None)
            if a is None:
                out["trees"].append({"xact_id": t.xact_id, "error": "unknown or repeated activity id"})
                continue
            out["trees"].append(check(a, t, units, fns))
        for x in given:
            out["trees"].append({"xact_id": x, "error": "no answer"})
        print(d["protocol_id"], "chunk", i, "usage", resp.usage.input_tokens, resp.usage.output_tokens, flush=True)
    if only:
        stored = json.loads(Path(stored_p).read_text())
        assert (stored["protocol_id"], stored["model"], stored["prompt_sha256"]) == (
            d["protocol_id"], MODEL, out["prompt_sha256"]), "stored read: other protocol, model or prompt"
        by_act = {a["xact_id"]: a for a in d["activities"]}
        kept = {}
        for t in stored["trees"]:
            if t["xact_id"] in only:
                continue
            assert "error" not in t, t
            tree = Tree(xact_id=t["xact_id"], no_tests_reason=t["no_tests_reason"], reason=t["reason"],
                        nodes=[Node(**{k: n[k] for k in Node.model_fields}) for n in t["nodes"]],
                        qualifications=[Qual(**{k: q[k] for k in Qual.model_fields}) for q in t["qualifications"]])
            kept[t["xact_id"]] = check(by_act[t["xact_id"]], tree, units, fns)
        new = {t["xact_id"]: t for t in out["trees"]}
        assert set(kept) | set(new) == set(by_act), "stored read does not cover the other Activities"
        out["trees"] = [kept.get(x) or new[x] for x in by_act]
        out["requests"] = stored["requests"] + out["requests"]
        out["reread"] = {"activities": only, "stored_read_sha256": hashlib.sha256(Path(stored_p).read_bytes()).hexdigest(),
                         "stored_generated_at": stored["generated_at"]}
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


def found_in(label, txt):
    """Normalised label inside the unit text; tolerates up to 3 single printed footnote letters inside the label
    ("Pregnancy Test a, serum and/or urineb" prints "Pregnancy Test, serum and/or urine")."""
    a, b = norm(label), norm(txt)
    if not a:
        return False
    if a in b:
        return True
    for start in range(len(b)):
        if b[start] != a[0]:
            continue
        i, j, gaps = 0, start, 0
        while i < len(a) and j < len(b):
            if a[i] == b[j]:
                i += 1
                j += 1
            elif gaps < 3 and b[j].isalpha() and j + 1 < len(b) and b[j + 1] == a[i]:
                gaps += 1
                j += 1
            else:
                break
        if i == len(a):
            return True
    return False


def unit_text(uid, units, fns):
    if uid in units:
        return units[uid]["text"]
    if uid in fns:
        return fns[uid]["text"]
    return None


def check(a, t, units, fns):
    items = {it["ref"]: it for e in a["entries"] for it in e["items"]}
    entry_labels = {norm(e["label"]) for e in a["entries"]}
    act_fns = {f["id"] for f in a["soa_footnotes"]}
    entry_quote_units = {u for e in a["entries"] for u in e.get("quote_units", [])}
    nodes = {n.id: n for n in t.nodes}
    children = {}
    for n in t.nodes:
        children.setdefault(n.parent, []).append(n)
    rows = []
    for n in t.nodes:
        txt = unit_text(n.unit, units, fns)
        r = n.model_dump()
        r["unit_ok"] = txt is not None
        r["label_found"] = bool(txt) and found_in(n.label, txt)
        r["parent_ok"] = n.parent == "activity" or (n.parent in nodes and nodes[n.parent].kind == "group")
        r["item_ok"] = (n.detail_item == "") or (n.detail_item in items)
        r["element"] = units[n.unit]["element"] if n.unit in units else None
        r["footnote"] = fns[n.unit]["iri"] if n.unit in fns else None
        ok = r["unit_ok"] and r["label_found"] and r["parent_ok"] and r["item_ok"]
        why = ""
        verify = ""
        if ok and n.kind == "test":
            it = items.get(n.detail_item)
            as_test = (n.unit in units and units[n.unit]["type"] in TEST_UNIT_TYPES) or norm(n.label) == norm(txt)
            item_match = it is not None and (norm(it["item"]) in norm(n.label) or norm(n.label) in norm(it["item"]))
            if item_match and as_test:
                why = "detail item"
            elif n.unit in act_fns:
                why = "SoA footnote of this Activity"
            elif item_match:
                verify = "detail item in running text"
        elif ok and n.kind == "group":
            if norm(n.label) in entry_labels or any(norm(n.label) == norm(e) for e in entry_labels):
                why = "entry label"
            else:
                for c in children.get(n.id, []):
                    cu = units.get(c.unit)
                    if cu is None:
                        continue
                    ctx = " ".join(cu.get(k, "") for k in ("list_lead", "column_header", "column_group", "section"))
                    if norm(n.label) and norm(n.label) in norm(ctx):
                        why = "printed above its tests"
                        break
        r["check"] = "pass" if ok else "fail"
        r["auto_by"] = why
        r["verify"] = verify
        r["status"] = ("auto-accepted" if why else "toReview") if ok else "finding"
        rows.append(r)
    quals = []
    for q in t.qualifications:
        txt = unit_text(q.unit, units, fns)
        r = q.model_dump()
        r["unit_ok"] = txt is not None
        r["quote_found"] = bool(txt) and bool(norm(q.quote)) and norm(q.quote) in norm(txt)
        r["target_ok"] = q.applies_to == "activity" or q.applies_to in nodes
        r["element"] = units[q.unit]["element"] if q.unit in units else None
        r["footnote"] = fns[q.unit]["iri"] if q.unit in fns else None
        ok = r["unit_ok"] and r["quote_found"] and r["target_ok"]
        why = ""
        verify = ""
        in_fn = q.applies_to == "activity" and q.unit in act_fns
        with_node = q.applies_to in nodes and nodes[q.applies_to].unit == q.unit
        if ok and q.kind != "other" and in_fn:
            why = "SoA footnote of this Activity"
        elif ok and q.kind != "other" and with_node:
            why = "printed with its node"
        elif ok and (in_fn or with_node):
            verify = "kind other"
        elif ok and q.unit in entry_quote_units:
            verify = "quote of a linked entry"
        auto = bool(why)
        r["check"] = "pass" if ok else "fail"
        r["auto_by"] = why
        r["verify"] = verify
        r["status"] = ("auto-accepted" if auto else "toReview") if ok else "finding"
        quals.append(r)
    covered = {n.detail_item for n in t.nodes if n.detail_item}
    return {"xact_id": a["xact_id"], "name": a["name"], "iri": a["iri"], "nodes": rows, "qualifications": quals,
            "no_tests_reason": t.no_tests_reason, "reason": t.reason,
            "items_not_in_tree": [r for r in items if r not in covered]}


if __name__ == "__main__":
    main()
