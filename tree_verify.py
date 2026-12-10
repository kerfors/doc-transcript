"""Activity test trees, step 2b: independent AI check of the lines the stricter auto-accept rules sent to review.

tree_read.py marks a line with "verify" when it went to review only because of the stricter rules (a detail item
test printed inside running text; a qualification of kind "other"; a qualification found in a quote of a linked
entry). This step shows each such line, with the printed passage it came from, to a second reading with its own
prompt; the model never sees the first reader's reasons. Answer per line: confirm or reject, with a reason.
tree_write.py auto-accepts confirmed lines (ct:autoAcceptedBy "AI check"); rejected lines stay toReview, with the
reason in the review sheet. Lines already auto-accepted, findings and other review lines are not sent.

Usage: python3 tree_verify.py INPUTS_JSON READ_JSON OUT_JSON [CHUNK] [--stored STORED_VERIFY_JSON]
With --stored, for a read made with tree_read.py --reread: the lines of the Activities that were not read again keep
their stored verdicts (and the stored requests stay in the PROV); only the lines of the re-read Activities are sent.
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
PROMPT = HERE / "prompts" / "activity_tree_check_v1.md"


class Verdict(BaseModel):
    id: str
    verdict: Literal["confirm", "reject"]
    reason: str


class Answer(BaseModel):
    lines: list[Verdict]


def candidates(d, rd):
    units = {u["id"]: u for u in d["units"]}
    fns = {f["id"]: f for f in d["footnotes"]}

    def passage(uid):
        if uid in fns:
            return {"text": fns[uid]["text"], "page": "SoA footnote", "section": ""}
        u = units[uid]
        return {"text": u["text"], "page": u["page"], "section": u.get("section", "")}

    lines = []
    for t in rd["trees"]:
        if "error" in t:
            continue
        nodes = {n["id"]: n for n in t["nodes"]}

        def path(nid):
            out = []
            while nid in nodes:
                out.insert(0, nodes[nid]["label"])
                nid = nodes[nid]["parent"]
            return out

        for n in t["nodes"]:
            if n["status"] == "toReview" and n.get("verify"):
                lines.append({"id": f"{t['xact_id']}|{n['id']}", "activity": t["name"], "claim": "test",
                              "label": n["label"], "groups": path(n["parent"]), "passage": passage(n["unit"])})
        for k, q in enumerate(t["qualifications"]):
            if q["status"] == "toReview" and q.get("verify"):
                target = ("the activity" if q["applies_to"] == "activity" else
                          f"{nodes[q['applies_to']]['kind']} \"{' / '.join(path(q['applies_to']))}\"")
                lines.append({"id": f"{t['xact_id']}|q{k}", "activity": t["name"], "claim": "qualification",
                              "kind": q["kind"], "quote": q["quote"], "target": target,
                              "passage": passage(q["unit"])})
    return lines


def main():
    stored = None
    if "--stored" in sys.argv:
        k = sys.argv.index("--stored")
        stored = json.loads(Path(sys.argv[k + 1]).read_text())
        del sys.argv[k:k + 2]
    in_p, read_p, out_p = sys.argv[1:4]
    chunk = int(sys.argv[4]) if len(sys.argv) > 4 else 40
    d = json.loads(Path(in_p).read_text())
    rd = json.loads(Path(read_p).read_text())
    lines = candidates(d, rd)
    kept = {}
    if stored:
        reread = rd["reread"]["activities"]
        assert stored["read_sha256"] == rd["reread"]["stored_read_sha256"], "stored verify is not of the stored read"
        assert stored["prompt_sha256"] == hashlib.sha256(PROMPT.read_bytes()).hexdigest(), "stored verify: other prompt"
        for x in lines:
            if x["id"].split("|")[0] not in reread:
                kept[x["id"]] = stored["verdicts"][x["id"]]
        lines = [x for x in lines if x["id"] not in kept]
    out = {"protocol_id": d["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "read_sha256": hashlib.sha256(Path(read_p).read_bytes()).hexdigest(),
           "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "requests": stored["requests"] if stored else [], "verdicts": dict(kept)}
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
        got = {v.id for v in ans.lines}
        if got != given or len(ans.lines) != len(part):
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
