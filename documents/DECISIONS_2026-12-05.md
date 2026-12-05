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

Still open: FRBR register (registry vs sponsor manifestation); home of the table classes (D10); the 13 clean-19
protocols failing C4 and/or C2; SPARQL page default study (no structure graph); query 04 gives 8 rows in rdflib and 6 in
Oxigraph on NCT04456686.
