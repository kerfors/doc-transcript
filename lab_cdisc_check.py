"""Lab links to CDISC, step 2: AI checker. Flags doubtful links; does not make links or propose codes.

Usage: python3 lab_cdisc_check.py MATCH_JSON CDISC_FOR_ALL_DIR OUT_JSON

Checks every link with one LB test term (status autoAccepted or toReview), in batches of 50, with the term's CDISC
Definition and the chosen and remaining Dataset Specializations. Verdicts are keyed by the link target IRI.
Key: environment variable DOC_TRANSCRIPT_API_KEY.
"""
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import anthropic
import pyoxigraph as ox
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
EFFORT = "high"
HERE = Path(__file__).parent
PROMPT = HERE / "prompts" / "lab_cdisc_check_v1.md"
DEF_RQ = """PREFIX ct: <https://kerfors.github.io/cdisc-for-all/def/sdtm-ct/SDTM%20Terminology#>
SELECT ?code ?def WHERE { ?t ct:Codelist%20Code "C67154" ; ct:Code ?code ; ct:CDISC%20Definition ?def }"""
GRID_RQ = """PREFIX ds: <https://kerfors.github.io/cdisc-for-all/def/cosmos/cdisc_sdtm_dataset_specializations_latest#>
SELECT ?vlm ?short ?var ?val WHERE { ?r ds:domain "LB" ; ds:vlm_group_id ?vlm ; ds:short_name ?short ;
  ds:sdtm_variable ?var . VALUES ?var { "LBSPEC" "LBMETHOD" }
  OPTIONAL { ?r ds:assigned_value ?a } OPTIONAL { ?r ds:value_list ?b } BIND(COALESCE(?a, ?b) AS ?val) }"""


class RowVerdict(BaseModel):
    row_id: int
    test_verdict: Literal["agree", "doubt", "wrong"]
    specialization_verdict: Literal["agree", "doubt", "wrong", "not_applicable", "no_evidence"]
    reason: str


class Answer(BaseModel):
    rows: list[RowVerdict]


def main():
    m = json.load(open(sys.argv[1]))
    c4a, out_p = Path(sys.argv[2]), sys.argv[3]
    st = ox.Store()
    st.bulk_load(path=str(c4a / "base/sdtm-ct/sdtm-ct.ttl"), format=ox.RdfFormat.TURTLE)
    st.bulk_load(path=str(c4a / "base/cosmos/cosmos.ttl"), format=ox.RdfFormat.TURTLE)
    defs = {r["code"].value: r["def"].value for r in st.query(DEF_RQ)}
    dss = {}
    for r in st.query(GRID_RQ):
        d = dss.setdefault(r["vlm"].value, {"id": r["vlm"].value, "short_name": r["short"].value})
        d[r["var"].value] = r["val"].value if r["val"] is not None else None
    todo = [l for p in m["protocols"] for l in p["links"] if l["status"] != "noMatch" and len(l["codes"]) == 1]
    rows = []
    for i, l in enumerate(todo):
        rows.append({"row_id": i, "analyte_text": l["text"], "panel_or_label": l["panel"],
                     "activities": "; ".join(l["activity_names"]) or None, "protocol_states": l["protocol_states"],
                     "lb_test": {"code": l["code"], "LBTEST": l["lbtest"], "CDISC Definition": defs.get(l["code"])},
                     "chosen_specialization": dss.get(l["specialization"]),
                     "other_candidates": [dss[v] for v in l["candidates"] if v != l["specialization"]]})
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

    batches = [rows[i:i + 50] for i in range(0, len(rows), 50)]
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(run, batches))
    verdicts = {}
    for b in results:
        for r in b.get("rows", []):
            if 0 <= r["row_id"] < len(todo) and todo[r["row_id"]]["target"] not in verdicts:
                v = {k: r[k] for k in ("test_verdict", "specialization_verdict", "reason")}
                v["request_id"] = b["request_id"]
                verdicts[todo[r["row_id"]]["target"]] = v
    out = {"model": MODEL, "effort": EFFORT, "prompt_file": str(PROMPT.relative_to(HERE)),
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "match_sha256": hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),
           "requests": [{k: b.get(k) for k in ("request_id", "served_by", "usage", "input_sha256", "error")}
                        for b in results],
           "checked": len(todo), "answered": len(verdicts), "verdicts": verdicts}
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(len(todo), "checked;", len(verdicts), "answered;", sum(1 for b in results if "error" in b), "failed batches")


if __name__ == "__main__":
    main()
