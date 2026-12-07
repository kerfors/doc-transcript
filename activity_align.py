"""Activity details, step 1: carry over the Towards CDISC protocol context entries and align them with the transcript.

Every entry kind of the protocol context that describes something done at an SoA activity is read: panels,
measurements, instruments, lab_and_purpose, cross_references, and for cgt protocols immunogenicity, endpoint_assays,
genetic_testing. Per entry: quote check against the transcript text on the cited page, bindings to transcript
elements, items (analytes, components) found on the entry's pages, the printed section in force on each page.
Links made by program, no AI:
  - an entry that names its SoA activity (soa_activities / soa_activity) -> the consolidated Activity of that name
    (normalised: letters and digits, lower case; activity name or one of its name variations);
  - a cross reference -> the Activities its SoA note refers to (note text matched to the consolidated notes);
  - a panel -> the Activities linked by the Towards CDISC name rule 1.0.0 (panel context members).
Entries left without a program link go to the AI link step.

Usage: python3 activity_align.py PID CONTEXT_JSON MEMBERS_JSON CONSOLIDATED_JSON FACTS_TRIG STRUCTURE_TRIG TEXT_TRIG OUT_JSON
"""
import json
import sys
from pathlib import Path

from lab_align import (activity_iris, analyte_elements, find_quote, norm, quote_hash, resolve_reference,
                       section_index, sections_by_page, sha256_file, transcript_index)

RULE_VERSION = "activity-align 0.2.0"

# entry kind -> (label field, items field, SoA name field)
KINDS = {
    "panels": ("panel_name", "analytes", None),
    "measurements": ("name", "components", "soa_activities"),
    "instruments": ("name", None, "soa_activities"),
    "lab_and_purpose": ("soa_activity", None, "soa_activity"),
    "cross_references": ("target_as_printed", None, None),
    "immunogenicity": ("measure", None, None),
    "endpoint_assays": ("what", None, None),
    "genetic_testing": ("what", None, None),
}
SKIP_ATTRS = {"evidence"}


def main():
    pid, ctx_p, mem_p, cons_p, facts_p, struct_p, text_p, out_p = sys.argv[1:9]
    ctx = json.loads(Path(ctx_p).read_text())
    mem = json.loads(Path(mem_p).read_text())
    cons = json.loads(Path(cons_p).read_text())
    acts = activity_iris(cons_p, facts_p)
    text, by_page, image_pages, kind_of, parent = transcript_index(struct_p, text_p)
    secs, toc, sparent, _ = section_index(struct_p)

    names = {}
    for a in cons["unified_activities"]:
        for n in {a["activity_name"], *a.get("name_variations", [])}:
            names.setdefault(norm(n), set()).add(a["xact_id"])
    notes = [(norm(a["annotation_text"]), a["referenced_xacts"], a["xannot_id"]) for a in cons["unified_annotations"]]
    panel_rule = {}
    for row in mem["rows"]:
        for nm in row["names"]:
            for cp in nm["context_panels"]:
                panel_rule.setdefault(cp, set()).add(row["xact_id"])

    entries = []
    for kind, (label_f, items_f, soa_f) in KINDS.items():
        for i, e in enumerate(ctx.get(kind, [])):
            pages = sorted({ev["page"] for ev in e.get("evidence", [])})
            quotes = []
            for ev in e.get("evidence", []):
                hit = find_quote(ev["quote"], [ev["page"]], text, by_page)
                shifted = None
                if hit is None and ev["page"] not in image_pages:
                    shifted = find_quote(ev["quote"], [ev["page"] - 1, ev["page"] + 1], text, by_page)
                quotes.append({"page": ev["page"], "quote": ev["quote"], "quote_sha256": quote_hash(ev["quote"]),
                               "image_page": ev["page"] in image_pages, "found": hit,
                               "found_on_other_page": shifted})
            items = []
            for it in (e.get(items_f) or []) if items_f else []:
                els = analyte_elements(it, pages, text, by_page)
                items.append({"item": it, "elements": els, "covered": bool(els)})
            page_secs = sections_by_page(quotes, items, pages, image_pages, secs, toc, sparent)
            sec_list = []
            for d in page_secs.values():
                if d and d["iri"] not in [x["iri"] for x in sec_list]:
                    sec_list.append({k: d[k] for k in ("iri", "identifier", "title", "from")})

            links = []
            soa_names = []
            if soa_f:
                v = e.get(soa_f)
                soa_names = [v] if isinstance(v, str) else list(v or [])
                for n in soa_names:
                    for x in sorted(names.get(norm(n), ())):
                        links.append({"xact_id": x, **acts[x], "by": "name match", "basis_text": n})
            if kind == "cross_references":
                nn = norm(e.get("soa_note", ""))
                for t, xs, xid in notes:
                    if nn and (nn in t or t in nn):
                        for x in xs:
                            links.append({"xact_id": x, **acts[x], "by": "SoA note", "basis_text": xid})
            if kind == "panels":
                for x in sorted(panel_rule.get(f"/panels/{i}", ())):
                    links.append({"xact_id": x, **acts[x], "by": "name rule 1.0.0", "basis_text": e[label_f]})
            uniq = {}
            for l in links:
                uniq.setdefault(l["xact_id"], l)

            attrs = {k: v for k, v in e.items() if k not in SKIP_ATTRS and k not in (items_f, soa_f, label_f)}
            text_quotes = [q for q in quotes if not q["image_page"]]
            entries.append({
                "entry_id": f"{kind}-{i + 1:02d}",
                "kind": kind,
                "pointer": f"/{kind}/{i}",
                "label": e.get(label_f) or "",
                "soa_names": soa_names,
                "attrs": attrs,
                "pages": pages,
                "sections": sec_list,
                "quotes": quotes,
                "items": items,
                "program_links": list(uniq.values()),
                "unmatched_soa_names": [n for n in soa_names if not names.get(norm(n))],
                "checks": {
                    "quotes_found": sum(1 for q in text_quotes if q["found"]),
                    "quotes_on_text_pages": len(text_quotes),
                    "quotes_on_image_pages": len(quotes) - len(text_quotes),
                    "items_covered": sum(1 for it in items if it["covered"]),
                    "items_total": len(items),
                },
            })

    out = {
        "protocol_id": pid,
        "rule_version": RULE_VERSION,
        "inputs": {
            "protocol_context": {"sha256": sha256_file(ctx_p), "prompt_version": ctx["provenance"]["prompt_version"],
                                 "model": ctx["provenance"]["model"], "pdf_sha256": ctx["provenance"]["pdf_sha256"]},
            "panel_context_members": {"sha256": sha256_file(mem_p), "name_rule_version": mem["name_rule_version"]},
            "consolidated": {"sha256": sha256_file(cons_p)},
            "facts": {"sha256": sha256_file(facts_p)},
            "structure": {"sha256": sha256_file(struct_p)},
            "text": {"sha256": sha256_file(text_p)},
        },
        "activities": [{"xact_id": x, **v} for x, v in acts.items()],
        "entries": entries,
    }
    Path(out_p).write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
