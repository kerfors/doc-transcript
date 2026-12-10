# doc-transcript

Transcripts of printed documents as RDF: structure, text and tables of clinical trial protocols, checked against
the page, using FaBiO/DoCO. Sibling of soa-tables; shares its corpus and file identity.

doc-transcript records what a document prints and where, as RDF. Each file of record (identified by its SHA-256, shared with soa-tables) is transcribed into sections, paragraphs, lists, labelled items, tables, redactions and pages, using FaBiO and DoCO plus a small set of own terms. Every element has a stable IRI and an anchor to its page and text, so other work can cite it, query it and trace back to it.

Nothing is interpreted. Meaning (USDM, M11, registry fields) is a separate reading that points into the transcript. Code transcribes wherever the page carries the evidence. AI only proposes for closed sets the page doesn't settle, and those proposals are stored, reviewed and recorded as provenance. Each transcript ships with its check report: every line accounted for, every page covered, labels in order, identical rebuild, tables cell by cell.

What a consumer of the published graphs can rely on, and what not: `documents/promise.md`.

The first document type is the clinical study protocol, read from soa-tables-collections. Structure graphs can be published; text graphs stay local.

## Status of this package
Starting point carried over from the exploratory test (2026-12-04, cloud scratch build, not yet a repo).
Code is unchanged from the test except the own-terms namespace (D15, decided 2026-12-05):
- Python package still `csp_transcribe/`; producer segment `csp-text-v1` (keep: it names the protocol producer).
- Own-terms namespace `https://kerfors.github.io/doc-transcript/id/terms/` (D15). Changed in code and queries;
  `documents/` keep the provisional `csp-transcribe/id/terms/` as the record of the test.
- `breadth.py` and `breadth_report.py` take their paths as arguments; `cid_test/verify.py` still has cloud paths
  (`/home/claude/...`).
- The USDM consumer experiment (`usdm_producer/`, `queries_usdm/`, `tables_breadth.py`) was removed 2026-12-05 as out
  of scope; it is in git history (68e913e). `results/breadth_tables/` keeps the summary of that table breadth run.
- No outputs with protocol text included (rebuild with `run.py`). `results/` holds check summaries only.
- Published (decided 2026-12-05): structure graph and `checks.json` (line ids only) of each protocol passing C1–C4,
  in soa-tables-collections beside the soa-tables facts (`collections/{c}/protocols/{pid}/doc-transcript/`); loaded
  by the soa-tables resolver and the SPARQL page. Currently 19 protocols (all of the clean 19). Text graphs are not published.
  Decisions of 2026-12-05: `documents/DECISIONS_2026-12-05.md`.
- Breadth run on the 19 clean protocols (2026-12-05, `results/breadth/clean19.txt`, soa-tables-collections f3c5a20):
  `results/breadth/results_clean19.csv`, identical to `results.csv` for these rows, plus C6 (19/19 pass).
  Rebuilt after the fixes of 2026-12-05 with doc-transcript 3c5c901 (soa-tables-collections d57f2cb):
  `results/breadth/results_clean19_pub.csv`, 16 pass C1–C4; these are the published graphs.
  Rebuilt after the gap fixes of 2026-12-05 with doc-transcript 5c064c8 (soa-tables-collections 10e37fb):
  `results/breadth/results_clean19_5c064c8.csv`, 19 pass C1–C4 and C6. Published graphs carry their own
  `ct:producerCommit` (3c5c901, c414058 or 5c064c8); they differ only where a fix changed that protocol.

## Layout
- `csp_transcribe/` extract (pdfplumber → JSON record), mint (local ids from the printed start: element IRIs
  `{file}/el/{id}`), rdf (structure + text graphs), tables
- `run.py` one protocol: SHA check against register, extract, mint, write graphs
- `checks.py` C1–C7 (`SKIP_C6` env var); table checks T1–T4 are in `csp_transcribe/tables.py`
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
  stricter auto-accept rules send to review (prompt `prompts/activity_tree_check_v1.md`); confirmed lines are
  auto-accepted with their own PROV, rejected lines stay to review
- `unlinked_items.py` review lines for Activity detail items that no Activity link covers (an entry linked by some of
  its items, eg Hemoglobin A1C, leaves the others, eg Folate, at no Activity): one no-Activity line per section in the
  published view JSON, with its own decision target; a decision marks those items in the Activity details graph
- `reviewer_links.py` links the reviewer adds (decision op `link`: an Activity, an entry, all or some of its items, a
  reason) where no program or AI link names the Activity; run before `unlinked_items.py`
- `crosswalk.py` element IRIs retired since the published build (`{pid}_crosswalk.trig`, cumulative, PROV) and check C9
  (no reuse of a retired IRI)
- `breadth.py`, `breadth_report.py` corpus runs
- `cid_test/` decoder for fonts without ToUnicode (NCT04323098), OCR agreement verifier, glyph sheet
- `queries/` transcript queries
- `documents/` findings (steps 1–9), vocabulary decision, handoff, start prompt
- `schemas/rdf/doc-transcript-terms.ttl` own terms (ct:); `tools/terms_page.py` generates the terms page
- `docs/` GitHub Pages site: `id/terms/` (terms page and Turtle), `404.html` (term IRIs to their row)
- `results/` breadth summaries (45 protocols; tables on 19)

## Usage (from the test)
    python3 run.py PDF PID COLLECTIONS_DIR OUTDIR
    python3 checks.py PDF PID COLLECTIONS_DIR OUTDIR
    python3 -m csp_transcribe.tables PDF OUTDIR PID soabox1,soabox2
    python3 breadth.py COLLECTIONS_DIR PDF_DIR OUT_DIR WORKERS [PROTOCOLS_FILE]; python3 breadth_report.py OUT_DIR
Python 3.10; pdfplumber, pypdf, rdflib; tesseract and fontTools for `cid_test/`.

## License
Derived content (structure graphs, check reports) is shared under
[CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/), as in soa-tables-collections. Structure graphs carry
printed headings, labels and captions of the source protocols; text graphs hold the protocol text and are not
published. Source protocol documents remain the property of their respective sponsors and are not
redistributed here.
