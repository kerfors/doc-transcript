"""Activity details, step 0 (only for protocols without a Towards CDISC protocol context): AI reading of the protocol
context, same prompt and schema as Towards CDISC (soa2usdm prompt 1.2.0, general profile), so that activity_align.py
reads it unchanged.

Usage: python3 context_read.py PID PDF CONSOLIDATED_JSON OUT_DIR

Writes to OUT_DIR:
  {pid}_protocol_context.json       the context (schema soa2usdm-protocol-context-general 1.1, validated against
                                    schemas/json/protocol-context-general.schema.json); provenance stamped here
  {pid}_protocol_context_run.json   the run record: model, effort, prompt file + sha256, input sha256, request id, usage
  {pid}_panel_context_members.json  empty panel members (no Towards CDISC name rule run): every panel goes to the AI
                                    link step
Input: the PDF's text page by page (pypdf), page images (pypdfium2, 150 dpi) for pages without a text layer, and the
SoA activities, cross-references and notes from the consolidated SoA (as soa2usdm tools/protocol_context_inputs.py).
Quotes are checked against the transcript in activity_align.py, not here.
"""
import base64
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import jsonschema
import pypdf
import pypdfium2

MODEL = "claude-opus-5-5"
EFFORT = "high"
PROMPT_VERSION = "1.2.0"
HERE = Path(__file__).resolve().parent
PROMPT = HERE / "prompts" / "protocol_context_general_v1.md"
SCHEMA = HERE / "schemas" / "json" / "protocol-context-general.schema.json"
NO_TEXT = "[no text layer on this page]\n"


def soa_inputs(cons):
    acts = {a["xact_id"]: a["activity_name"] for a in cons["unified_activities"]}
    activities = [a["activity_name"] for a in cons["unified_activities"] if not a["is_section_header"]]
    refs, notes = [], []
    for u in cons["unified_annotations"]:
        bound = [acts[x] for x in u.get("referenced_xacts", [])]
        bound += [acts[c["xact_id"]] for c in u.get("cell_references", [])
                  if c.get("xact_id") in acts and acts[c["xact_id"]] not in bound]
        notes.append({"marker": u["display_markers"], "type": u["annotation_type"], "text": u["annotation_text"],
                      "activities": bound})
        if u.get("document_references"):
            refs.append({"annotation_text": u["annotation_text"], "document_references": u["document_references"]})
    return {"soa_activities": activities, "soa_cross_references": refs, "soa_notes": notes}


def main():
    pid, pdf_p, cons_p, out_dir = sys.argv[1:5]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pdf_bytes = Path(pdf_p).read_bytes()
    reader = pypdf.PdfReader(pdf_p)
    parts, empty = [], []
    for n, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if not text.strip():
            empty.append(n)
        parts.append(f"\n===== PAGE {n} =====\n" + (text if text.strip() else NO_TEXT))
    pages_txt = "".join(parts)
    soa = soa_inputs(json.loads(Path(cons_p).read_text()))
    user_text = "PAGES\n" + pages_txt + "\n\nSOA INPUTS\n" + json.dumps(soa, indent=1, ensure_ascii=False)
    content = [{"type": "text", "text": user_text}]
    doc = pypdfium2.PdfDocument(pdf_p)
    for n in empty:
        buf = io.BytesIO()
        doc[n - 1].render(scale=150 / 72).to_pil().save(buf, format="PNG")
        content.append({"type": "text", "text": f"Page image, page {n}:"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                    "data": base64.b64encode(buf.getvalue()).decode("ascii")}})
    client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    with client.messages.stream(model=MODEL, max_tokens=64000, system=PROMPT.read_text(),
                                output_config={"effort": EFFORT},
                                messages=[{"role": "user", "content": content}]) as stream:
        resp = stream.get_final_message()
        request_id = stream.request_id
    if resp.stop_reason != "end_turn":
        raise SystemExit(f"stopped: {resp.stop_reason}")
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    ctx = json.loads(text)
    ctx["provenance"] = {"prompt_version": PROMPT_VERSION, "model": resp.model,
                         "extracted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "pdf_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                         "pages_file_sha256": hashlib.sha256(pages_txt.encode("utf-8")).hexdigest()}
    jsonschema.validate(ctx, json.loads(SCHEMA.read_text()))
    (out / f"{pid}_protocol_context.json").write_text(json.dumps(ctx, indent=1, ensure_ascii=False))
    run = {"protocol_id": pid, "model": MODEL, "served_by": resp.model, "effort": EFFORT,
           "prompt_file": str(PROMPT.relative_to(HERE)), "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
           "input_sha256": hashlib.sha256(user_text.encode("utf-8")).hexdigest(), "image_pages": empty,
           "request_id": request_id, "usage": resp.usage.to_dict()}
    (out / f"{pid}_protocol_context_run.json").write_text(json.dumps(run, indent=1, ensure_ascii=False))
    members = {"protocol_id": pid, "name_rule_version": "none (no Towards CDISC panel members; panels go to the AI link step)",
               "rows": []}
    (out / f"{pid}_panel_context_members.json").write_text(json.dumps(members, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
