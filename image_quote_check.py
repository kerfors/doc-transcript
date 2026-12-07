"""Activity details, step 2b: confirm quotes on image-only pages from the page image.

The transcript has no text on an image-only page, and soa-tables covers only SoA pages. For each quote cited on such a
page (and not found in soa-tables) the model reads the page image and says whether the quote is printed there
verbatim. Items (analytes, components) not found elsewhere are checked the same way on the entry's image pages.
Only the verdict is used: a verbatim quote or item counts as found; the reading itself is not data.

Usage: python3 image_quote_check.py ALIGN_JSON PDF OUT_JSON
"""
import base64
import hashlib
import io
import json
import os
import sys
from pathlib import Path

import anthropic
import pypdfium2
from pydantic import BaseModel

MODEL = "claude-opus-5-5"
EFFORT = "high"
PROMPT = Path(__file__).parent / "prompts" / "image_quote_check_v1.md"


class Check(BaseModel):
    n: int
    verdict: str
    as_printed: str


class Answer(BaseModel):
    checks: list[Check]


def page_png(pdf, page):
    img = pypdfium2.PdfDocument(pdf)[page - 1].render(scale=200 / 72).to_pil()
    b = io.BytesIO()
    img.save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def main():
    align_p, pdf, out_p = sys.argv[1:4]
    al = json.loads(Path(align_p).read_text())
    todo = {}
    for e in al["entries"]:
        for i, q in enumerate(e["quotes"]):
            if q["image_page"] and not q["found_in_soa_tables"]:
                todo.setdefault(q["page"], []).append(("quote", e["entry_id"], i, q["quote"]))
        img = [q["page"] for q in e["quotes"] if q["image_page"]]
        for k, it in enumerate(e["items"]):
            if not it["covered"] and img:
                for pg in sorted(set(img)):
                    todo.setdefault(pg, []).append(("item", e["entry_id"], k, it["item"]))
    out = {"protocol_id": al["protocol_id"], "model": MODEL, "effort": EFFORT,
           "prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(), "checks": []}
    if todo:
        client = anthropic.Anthropic(api_key=os.environ["DOC_TRANSCRIPT_API_KEY"], base_url="https://api.anthropic.com")
    for page, qs in sorted(todo.items()):
        text = "\n".join(f"{k}. {q}" for k, (_, _, _, q) in enumerate(qs, 1))
        resp = client.messages.parse(
            model=MODEL, max_tokens=8000, system=PROMPT.read_text(), output_config={"effort": EFFORT},
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": page_png(pdf, page)}},
                {"type": "text", "text": f"Page {page}. Quotes:\n{text}"}]}],
            output_format=Answer)
        for c in resp.parsed_output.checks:
            what, eid, i, q = qs[c.n - 1]
            out["checks"].append({"what": what, "entry_id": eid, "index": i, "page": page, "verdict": c.verdict,
                                  "as_printed": c.as_printed, "request_id": resp._request_id})
        print(al["protocol_id"], page, [c.verdict for c in resp.parsed_output.checks], flush=True)
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
