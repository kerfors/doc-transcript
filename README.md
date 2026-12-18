# doc-transcript

Transcripts of printed documents as RDF, and readings of what they say about the SoA Activities: structure, text and
tables of clinical trial protocols, checked against the page, using FaBiO/DoCO; aspect graphs linked to soa-tables
Activities. Sibling of soa-tables; shares its corpus and file identity.

doc-transcript records what a document prints and where, as RDF. Each file of record (identified by its SHA-256, shared with soa-tables) is transcribed into sections, paragraphs, lists, labelled items, tables, redactions and pages, using FaBiO and DoCO plus a small set of own terms. Every element has a stable IRI and an anchor to its page and text, so other work can cite it, query it and trace back to it.

Two layers, kept apart. The transcript (evidence layer) interprets nothing. Code transcribes wherever the page carries the evidence. AI only proposes for closed sets the page doesn't settle, and those proposals are stored, reviewed and recorded as provenance. Each transcript ships with its check report: every line accounted for, every page covered, labels in order, identical rebuild, tables cell by cell. The aspect graphs (meaning layer) do interpret: AI reads what the protocol says about each SoA Activity, the program checks every reading against the transcript, and every statement carries its review status and PROV. Meaning in outside vocabularies (CDISC, USDM, M11, registry fields) is a separate step that points into both layers, not done here.

The name says transcript; since 2026-12-07 the repo also produces the aspect readings, so its scope is wider than the name. The name stays (decided 2026-12-10): it is in the term namespace (ct:) that every published graph uses.

What a consumer of the published graphs can rely on, and what not: `documents/promise.md`.

Scope: semantic data, made in a transparent way, from clinical trial design documents. Aspects, not the complete
content. For protocols the subject is the Activity consolidated by soa-tables from the SoA tables; details printed
elsewhere in the protocol (lab appendix, eligibility, objectives and endpoints, safety text) are gathered to the
Activities as aspect graphs. Mapping to outside vocabularies (CDISC terminology, USDM, M11) is out of scope (decided
2026-12-08).

The first document type is the clinical study protocol, read from soa-tables-collections. Structure graphs can be published; text graphs stay local.

## Status
State 2026-12-10 (main 6b93a8d, soa-tables-collections 59a2f7a). All 45 register protocols are published, failed
checks included (`checks.json`) and known shortfalls in `document_traits.csv` (collections root). Per protocol, in
soa-tables-collections `collections/{c}/protocols/{pid}/`:
- `doc-transcript/`: structure graph, context graph, notes graph, check report (45); crosswalk (17, where a
  republish retired element IRIs); overrides (4).
- `aspects/`: Activity details graph (with section links and reviewer links), Activity test trees graph, review page,
  view JSON and decisions sidecar, images of the cited pages, and the protocol context the details are read from
  (`aspects/context/`, 45).
Text graphs are not published. What each published file says: `documents/promise.md`.

Carried over from the exploratory test (2026-12-04) and still true:
- Python package still `csp_transcribe/`; producer segment `csp-text-v1` (keep: it names the protocol producer).
- Own-terms namespace `https://kerfors.github.io/doc-transcript/id/terms/` (D15). `documents/` from the test keep the
  provisional `csp-transcribe/id/terms/` as the record of the test.
- `breadth.py` and `breadth_report.py` take their paths as arguments; `cid_test/verify.py` still has cloud paths
  (`/home/claude/...`).
- The USDM consumer experiment (`usdm_producer/`, `queries_usdm/`, `tables_breadth.py`) was removed 2026-12-05 as out
  of scope; it is in git history (68e913e). `results/breadth_tables/` keeps the summary of that table breadth run.
- CDISC term matching (lab and VS/EG links to cdisc-for-all) was removed 2026-12-08 as out of scope; its end state is
  kept at tag `cdisc-exploration` (7f14511).
- No outputs with protocol text included (rebuild with `run.py`). `results/` holds check summaries of the first breadth
  runs (2026-12-05, clean 19); decisions of that day: `documents/DECISIONS_2026-12-05.md`.

Known gaps, next steps:
- The earlier project's name is still in data and AI input: `schema_name` (`soa2usdm-protocol-context-*`) and `$id` in
  the JSON schemas, the prompts and the 90 published `aspects/context/` files, `context_read.py`'s members record, and
  the header of `prompts/protocol_context_general_v1.md` (its sha256 is in the 3 published context run records). Kept:
  renaming changes inputs that the Activity details graphs and run records name by sha256.

## Layout
- `csp_transcribe/` extract (pdfplumber → JSON record), mint (local ids from the printed start: element IRIs
  `{file}/el/{id}`), rdf (structure + text graphs), tables
- `run.py` one protocol: SHA check against register, extract, mint, write graphs
- `checks.py` C1–C8 (`SKIP_C6` env var); table checks T1–T4 (C8) are in `csp_transcribe/tables.py`; borderless tables
  (horizontal rules only) in `csp_transcribe/borderless.py`
- `aspects_crosswalk.py` re-points an aspect graph through the crosswalk after a republish (quotes and items placed in
  the fewest successor elements that print their words, e.g. cells of a table that was flowed text; other uses by single
  successor)
- `context.py` printed context links added to a built transcript (`{pid}_context.trig`: box parts to the box's
  section, list to its lead paragraph, table cell to its column header, and in borderless tables to the bold group head
  above it) and check C10 (both ends of every link resolve); the structure graph is not changed
- `notes.py` abbreviation entries, footnote references and citation references added to a built transcript
  (`{pid}_notes.trig`: each printed abbreviation list entry or 'Abbreviations:' note pair with its short form and
  expansion, each raised footnote mark to the element that prints its note, each raised citation number to the
  reference list item printed with that number; read from the PDF lines) and check C11 (all ends resolve, cited
  elements are reference list items, the PDF lines read equal the transcript's); the structure graph is not changed
- `tree_inputs.py`, `tree_read.py`, `tree_write.py` Activity test trees (`aspects/rdf/{pid}_activity_tests.trig`): per
  SoA Activity with test-like Activity details, the tests the protocol prints for it, the printed groups above them and
  the qualifications it states (specimen, preparation, timing, condition, performed by, method, optional), read by AI
  from the published details, SoA footnotes and transcript elements with their printed context; labels and quotes
  verbatim, anchored to `/el/` elements or soa-tables footnotes; no test-name normalisation, no codes; program checks
  and review by exception (prompt `prompts/activity_tree_v1.md`); `tree_verify.py` checks, independently, the lines the
  stricter auto-accept rules send to review (prompt `prompts/activity_tree_check_v1.md`); confirmed lines get
  their own status `ct:ReviewStatus-aiConfirmed` (not auto-accepted; `tree_status.py` split the published graphs
  on 2026-12-11), rejected lines stay to review; `tree_read.py --reread` re-reads named Activities
  only (eg after reviewer links), `tree_verify.py --stored` checks a stored reading; an Activity with no tests printed
  carries the reason (`ct:noTestsReason`); `tree_recheck.py` checks again, with the passage of the target test or
  group (prompt `prompts/activity_tree_check_v2.md`), the rejected qualifications whose quote is printed in another
  element (a footnote or note under a table)
- `oe_inputs.py`, `oe_read.py`, `oe_verify.py`, `oe_write.py` objectives and endpoints as printed entities
  (`aspects/rdf/{pid}_objectives_endpoints.trig`): per printing (synopsis, objectives section) the levels, objectives
  and endpoints as printed, verbatim labels anchored to `/el/` elements, grouping as printed (`ct:printedUnder`), the
  level as printed words, no codes; read by AI from transcript units with their printed context (prompt
  `prompts/oe_read_v2.md`), program checks (label words of the cited units) and auto-accept by layout rules; the rest
  checked independently by `oe_verify.py` (prompt `prompts/oe_check_v2.md`) -> `aiConfirmed` or to review; the
  published objective/endpoint Activity links are placed (`ct:LinkPlacement`) on the entity whose label holds their
  quote, the links are not changed; no estimands, analysis or CDISC/USDM/M11 terms; an accepted `splitColumns`
  override (a two-column O/E table read as text) is read through: each member's printed lines split at the column
  boundary into two units (`ct:readWithOverride` on the lines read from them)
- `unlinked_items.py` review lines for Activity detail items that no Activity link covers (an entry linked by some of
  its items, eg Hemoglobin A1C, leaves the others, eg Folate, at no Activity): one no-Activity line per section in the
  published view JSON, with its own decision target; a decision marks those items in the Activity details graph
- `reviewer_links.py` links the reviewer adds (decision op `link`: an Activity, an entry, all or some of its items, a
  reason) where no program or AI link names the Activity; run before `unlinked_items.py`
- `shacl_check.py` validates the published graphs against `shapes/graph_shapes.ttl` (each graph alone) and
  `shapes/link_shapes.ttl` (union of a protocol's graphs and its soa-tables facts graph); how to run it and which
  promise each shape checks: `documents/promise.md` "How to verify"
- `cq_test.py` competency questions (`queries/cq/cq*.rq`, one question per file) as tests over the published graphs:
  answer row counts per question and protocol must equal `queries/cq/expected/counts.tsv` (catches change; update
  on purpose with `--update-counts` after a republish), and frozen answers checked by a person against the PDF
  (`queries/cq/expected/{cq}_{pid}.tsv`) must be returned unchanged
- `publish_gate.py` runs `shacl_check.py` (changed protocols) and `cq_test.py` (all protocols) on the collections
  tree as it will be published, before anything is staged; its one-line result goes into the collections commit
  message
- `crosswalk.py` element IRIs retired since the published build (`{pid}_crosswalk.trig`, cumulative, PROV) and check C9
  (no reuse of a retired IRI)
- `details_fix.py` one-time fix of the activity details graphs found by `shacl_check.py` (2026-12-11): AI detail
  readings with no Activity link and no review status get `toReview`; NCT04184622's two re-point runs get one PROV
  activity each (pairing evidence: `results/details_fix/NCT04184622_repoint_runs.json`)
- `aspects_reiri.py` one-time re-point of aspect graphs from the old positional element IRIs to `/el/` IRIs (2026-12-08)
- `override_propose.py`, `override_align.py`, `override_write.py`, `override_apply.py` overrides: AI-proposed
  corrections of section-semantic faults (table bands, header rows), bound to elements by page, class and quote hash,
  reviewed by a person, written as `{pid}_overrides.trig` (public half) with PROV; `override_apply.py` builds the
  reviewed view; the transcript graphs are not changed (prompt `prompts/override_propose_v1.md`)
- `docling_header_propose.py` header-row override proposals where Docling marks a first row as column header and the
  bold rule did not
- `columns_propose.py` `splitColumns` override proposals: on a page whose two-column layout was read as text, the
  elements whose printed lines hold words of both columns (header element named by a person; boundary and members by
  program)
- `ai_check.py`, `ai_check_score.py` AI checker: reads a section of the transcript against page images and page text
  and lists suspected faults for review; never writes to a graph (prompts `prompts/ai_check_*.md`)
- `context_read.py`, `activity_align.py`, `activity_link.py`, `image_quote_check.py`, `activity_write.py`,
  `activity_keys.py`, `activity_review_page.py` Activity details (`aspects/rdf/{pid}_activity_details.trig`): the AI
  protocol context reading (`aspects/context/`, read once from an earlier project and copied unchanged;
  `context_read.py` only where none existed, prompts
  `prompts/protocol_context_*_v1.md`, schemas `schemas/json/`), aligned with the transcript and linked to soa-tables
  Activities by program, AI link proposals checked by program (`prompts/activity_link_v1.md`), quotes on image-only
  pages confirmed from the page image, the graph with review status and PROV, `ct:activityQualifiedKey` and its check
  against soa-tables names, and the review page with the cited page images. `lab_align.py` (lab appendix pilot) holds
  the shared helpers
- `section_candidates.py`, `section_link.py`, `section_write.py` section links: eligibility, objectives/endpoints and
  safety text linked to SoA Activities; program candidates, AI verdicts and additions checked by program
  (`prompts/section_link_v1.md`), added to the Activity details graph; `section_add.py` adds the links of units that
  are new after a transcript republish (run 2, next free entry numbers) beside the published ones;
  `criterion_text.py` adds to each eligibility criterion entry the whole printed text of its criterion (element and
  sub-items, transcript text, no AI)
- `breadth.py`, `breadth_report.py` corpus runs
- `cid_test/` decoder for fonts without ToUnicode (NCT04323098), OCR agreement verifier, glyph sheet
- `queries/` example queries, also on the soa-tables SPARQL page: 01–04 transcript, 05 Activity details, 06 Activity
  test trees (with `noTestsReason`), 07 objectives and endpoints as printed (levels, role words, placed Activity links),
  08 whole printed text of eligibility criteria that name Activities (`ct:printedCriterion`)
- `documents/` `promise.md` (what consumers can rely on); record of the start (2026-12-04/05): findings (steps 1–9),
  vocabulary decision, decisions of 2026-12-05, handoff, start prompt
- `prompts/` AI prompts, versioned by file name; `schemas/json/` protocol context schemas
- `show.py`, `runq.py`, `tools_inspect_layout.py` small helpers (print a transcript tree, run `queries/` on local
  graphs, font census of a PDF)
- `schemas/rdf/doc-transcript-terms.ttl` own terms (ct:); `tools/terms_page.py` generates the terms page
- `docs/` GitHub Pages site: `id/terms/` (terms page and Turtle), `404.html` (term IRIs to their row)
- `results/` breadth summaries of the first runs (45 protocols; tables on 19), AI checker reference set

## Usage
    python3 run.py PDF PID COLLECTIONS_DIR OUTDIR
    python3 checks.py PDF PID COLLECTIONS_DIR OUTDIR
    python3 -m csp_transcribe.tables PDF OUTDIR PID soabox1,soabox2
    python3 breadth.py COLLECTIONS_DIR PDF_DIR OUT_DIR WORKERS [PROTOCOLS_FILE]; python3 breadth_report.py OUT_DIR
Every other script states its arguments in its docstring. Order per protocol: `run.py`, `checks.py`, `crosswalk.py`
(republish only), `override_align.py` re-resolve and `override_write.py` (republish of a protocol with overrides),
`context.py`, `notes.py`; aspects: `activity_align.py` ... `activity_write.py`,
`section_candidates.py` ... `section_write.py` (`section_add.py` after a republish), `criterion_text.py`,
`reviewer_links.py`, `unlinked_items.py`, `tree_inputs.py` ...
`tree_write.py`, `tree_recheck.py`, `oe_inputs.py` ... `oe_write.py`; `aspects_crosswalk.py` after a republish that retired element IRIs.
Before staging: `publish_gate.py`.
Python 3.10; pdfplumber, pypdf, rdflib; tesseract and fontTools for `cid_test/`. AI steps use the Anthropic API (key
in `DOC_TRANSCRIPT_API_KEY`).

## License
Derived content (transcript and aspect graphs, check reports) is shared under
[CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/), as in soa-tables-collections. Structure graphs carry
printed headings, labels and captions of the source protocols; aspect graphs carry short quotes, and
images of the cited pages are published beside them; text graphs hold the protocol text and are not
published. Source protocol documents remain the property of their respective sponsors and are not
redistributed here.
