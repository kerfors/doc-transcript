# What doc-transcript promises

For anyone who queries or links to the published graphs. Written 2026-12-09, updated 2026-12-10. The soa-tables promise for Activity
IRIs is in soa-tables `documents/identity.md` ("Promise to consumers").

## What is published

Per protocol, beside the soa-tables facts in soa-tables-collections (`collections/{c}/protocols/{pid}/`):

| File | Graph | What it says |
|---|---|---|
| `doc-transcript/rdf/{pid}_structure.trig` | `{file}/csp-text-v1` | Sections, paragraphs, lists, items, tables (rows, cells), notes, pages, and where each element is printed. Headings, labels and captions are included; body text is not. |
| `doc-transcript/{pid}_checks.json` | – | The check report of that build (C1–C8, C10 and C11; C9 after a republish), failures included. |
| `doc-transcript/rdf/{pid}_context.trig` | `{file}/csp-text-v1/context` | Printed context links: section, list lead, column header, column group. |
| `doc-transcript/rdf/{pid}_notes.trig` | `{file}/csp-text-v1/notes` | Abbreviation entries (short form and expansion as printed), footnote marks linked to their notes, and citation numbers linked to reference list entries. |
| `doc-transcript/rdf/{pid}_crosswalk.trig` | `{file}/crosswalk/{from}-{to}`, one per republish step | Element IRIs retired by a republish and their successors (only where a republish retired some). |
| `doc-transcript/rdf/{pid}_overrides.trig` | `{file}/overrides` | Reviewed corrections to the transcript (only where there are some). |
| `aspects/rdf/{pid}_activity_details.trig` | `{file}/activity-details-v1` | Details gathered to soa-tables Activities, each anchored to the quotes it rests on: entries of the protocol context reading, links from eligibility, objectives/endpoints and safety text, links a reviewer added, and detail items no Activity link covers. |
| `aspects/rdf/{pid}_activity_tests.trig` | `{file}/activity-tests-v1` | Per Activity, the tests printed for it, the printed groups above them and the qualifications stated, verbatim, each anchored to an element or an SoA footnote; where no test is printed, the reason (`ct:noTestsReason`). |
| `aspects/{pid}_activity_review.json`, `.html`, `_decisions.json` | – | View JSON of the Activity details for pages, the review page, and the review decisions applied to the graph. |
| `aspects/context/{pid}_*.json`, `aspects/pages/{pid}_p{n}.png` | – | The protocol context reading the details are read from (inputs, by sha256), and images of the pages the quotes cite. |

Text graphs (the full printed text) are not published. Printed text appears only as headings, labels, captions,
quotes in aspect graphs, and abbreviation entries, footnote marks and citation numbers in notes graphs.

## Promises

1. **Identity.** `{file}` is the SHA-256 of the PDF. An element IRI `{file}/el/{local}` is minted from the page and
   the printed start of the element. It names the same printed element in every later build where that start is
   unchanged.
2. **No reuse.** A retired element IRI is never given to another element (check C9). Each retirement is listed in the
   cumulative crosswalk, with `dct:isReplacedBy`, `ct:mergedInto`, `ct:splitInto` or no successor
   (`ct:Retirement-noSuccessor`). The aspect graphs are re-pointed through the crosswalk when a republish retires IRIs.
3. **Evidence, not meaning.** The structure, context and notes graphs say what is printed, where, and beside or under
   what. They use FaBiO, DoCO, PROV, DCT, OA and the own terms (`ct:`). No outside vocabulary (USDM, CDISC, M11) is
   used, and nothing is looked up.
4. **Additive layers.** Context, notes, overrides and aspects never change the structure graph. Every link points at
   element IRIs of that structure graph, and a check fails when one does not resolve (C10, C11, and the alignment of
   overrides).
5. **Provenance.** Every graph names the doc-transcript commit that built it (`ct:producerCommit`, kept in `main` by
   merge commits) and its inputs (collections commit, file SHA-256 values). The same PDF and the same commit give the
   same graph (C6).
6. **Reading is marked.** Everything an AI proposed is in a separate graph with PROV and a review status
   (`ct:ReviewStatus-autoAccepted`, `-aiConfirmed`, `-toReview`, `-accepted`, `-rejected`). `autoAccepted` means a
   program rule accepted it; `aiConfirmed` (test trees only) means only a second, independent AI reading confirmed it.
   Nothing AI-proposed is in the structure, context or notes graphs.
7. **Links to soa-tables.** An Activity link carries the Activity's qualified key (`ct:activityQualifiedKey`).
   `activity_keys.py` fails when the soa-tables name behind an Activity IRI has changed.
8. **Faults are shown.** A transcript is published with its failed checks in `checks.json` and its known shortfalls in
   `document_traits.csv` (collections root). It is not held back to look clean.

## Not promised

- Completeness. Only aspects related to the soa-tables Activities are gathered, not the whole protocol content.
- Complete test trees. A tree is read from the pages where the Activity details were found and from the SoA
  footnotes; a test or qualification printed elsewhere is missed. The same test printed in two places gives two
  nodes; they are not merged.
- That every element is right. Known faults are in the check reports and the backlog.
- A stable IRI when the printed start of an element changes between builds. The crosswalk says what became of it.
- The order of elements as identity. `ct:position` is layout order, not part of the IRI.
- Text graphs, or any service level. This is one person's experiment; there is no outside user yet.
