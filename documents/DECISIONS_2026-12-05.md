# Decisions 2026-12-05 (first working session)

Decided by Kerstin in the first doc-transcript working session. The handoff, findings and vocabulary decision in this
folder stay as the record of the test; where they list these items as open, this note supersedes them.

| # | Decision | Where |
|---|---|---|
| 1 | D15: own-terms namespace `https://kerfors.github.io/doc-transcript/id/terms/` (not w3id, not the soa-tables namespace). | doc-transcript 2dd5a35 |
| 2 | Structure graphs may be public, including section titles, labels, list markers and table/figure captions. Text graphs (paragraph and item text, anchors, running headers, cover text) are never published. | README License |
| 3 | Licences: code MIT (`LICENSE`), derived content CC-BY-4.0 (`LICENSE-CONTENT`), as in soa-tables-collections. Source protocols are not redistributed. | doc-transcript cd810b1 |
| 4 | Terms file `schemas/rdf/doc-transcript-terms.ttl`, served at the namespace via GitHub Pages (`docs/`). The DoCO/PROV pairing is stated as `rdfs:subClassOf` where every instance carries the standard type (soa-tables states no hierarchy). Former `docs/` moved to `documents/`. | doc-transcript 68e913e |
| 5 | Check reports carry no protocol text: C7 line misses as line ids only. | doc-transcript b2a09bb |
| 6 | Published structure graphs live in soa-tables-collections beside the soa-tables facts: `collections/{c}/protocols/{pid}/doc-transcript/rdf/{pid}_structure.trig` and `{pid}_checks.json`. | collections 4bf406e |
| 7 | Publish criterion: C1–C4 pass (C6 also passed). Pilot first (NCT04456686, NCT04304508), then the clean 19 run locally; published 6: NCT02701985, NCT04304508, NCT04456686, NCT04476108, NCT05620576, NCT05630196. | collections 06dc018, doc-transcript ae701f1, `results/breadth/results_clean19.csv` |
| 8 | The soa-tables resolver (`docs/404.html`) and SPARQL page load the structure graph where published. | soa-tables f5f4a5a, b4f6144 |
| 9 | Example queries stay in `doc-transcript/queries/`; the soa-tables SPARQL page reads them from the sibling checkout. Queries name the study with `VALUES ?key { "NCT…" }` (the page's Study selector). | soa-tables c5b1561, doc-transcript abf4278 |
| 10 | `usdm_producer/`, `queries_usdm/` and `tables_breadth.py` removed: outside doc-transcript's scope (in history up to 68e913e). | doc-transcript 25f2d16 |
| 11 | Fixes for the 13 failing protocols: C4 links box and table by normalised title (equal or containment, no 'Table N' prefix), with a page-only fallback when one table covers the box; C4 accepts a table split over several boxes; a page with images and no content line gets the added type `ct:ImagePage` (subClassOf fabio:Page) and counts in C2. Clean 19: 16 pass C1–C4 and C6; published 16 (10 new, 6 republished). | doc-transcript d4a3581, collections d57f2cb |
| 12 | Study schema: an embedded picture (touching tiles joined, >= 10% and < 80% of the page, not on a ruled table) becomes a figure box; the schema is boxed in 17 of 19. Each transcription records the doc-transcript commit that built it (`ct:producerCommit`); `run.py` refuses a dirty tree. Element IRIs are minted by position and may change between producer commits (15 renumbered in 7 protocols at this republish). Republished 16. | doc-transcript d7f3227, 3c5c901, collections 7fd4184, `results/breadth/results_clean19_pub.csv` |
| 13 | An image page (`ct:ImagePage`) gets `ct:withinSection` to the deepest section with text on an earlier and on a later page; no link when no section encloses it (the heading may be inside the image). Republished 4. | doc-transcript 41b6505, collections 10e37fb |
| 14 | A table box continues on a scanned page (one picture >= 80% of the page, text in a non-body font = OCR layer) directly after it in the same section; review note says the text is OCR. NCT05324124 box now p10–13. | doc-transcript c414058 |
| 15 | Numbered headings are not taken into a font-rule figure box (they had swallowed e.g. '8.1. Summary of Study Design' and '1.2 Schema'). Republished 5 (31 element IRIs renumbered). | doc-transcript 7103f9c, collections 4c25c3c |
| 16 | Scanned SoA pages: no OCR. The tables are already consolidated in soa-tables; image pages in a soa-tables table's page range that no box covers get one `ct:TableBox` per run, linked to the table, added type `ct:SoaTablesExtent`, IRI `img{page}-{t}`, no raw text, no position. First publication of NCT04557384, NCT03739203, NCT05324124: all 19 of the clean 19 published, all pass C1–C4 and C6. | doc-transcript 5c064c8, collections 4c25c3c, `results/breadth/results_clean19_5c064c8.csv` |

Still open: FRBR register (registry vs sponsor manifestation); home of the table classes (D10); NCT03739203 schema
is a scanned page (`ct:ImagePage`, no box); NCT04557384 synopsis line on p16 attached to the Table of Contents (TOC range
9–16, so image pages 13–15 link to it); SPARQL page default study (no structure graph); query 04 gives 8 rows in rdflib
and 6 in Oxigraph on NCT04456686; widening beyond the clean 19.
