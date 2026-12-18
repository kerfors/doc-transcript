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
| `aspects/rdf/{pid}_objectives_endpoints.trig` | `{file}/objectives-endpoints-v1` | Per printing (synopsis, objectives section), the levels, objectives and endpoints as printed, verbatim, each anchored to elements, with the grouping as printed (`ct:printedUnder`); and the place of each objective/endpoint Activity link on the objective or endpoint it quotes (`ct:LinkPlacement`). |
| `aspects/{pid}_activity_review.json`, `.html`, `_decisions.json` | – | View JSON of the Activity details for pages, the review page, and the review decisions applied to the graph. |
| `aspects/context/{pid}_*.json`, `aspects/pages/{pid}_p{n}.png` | – | The protocol context reading the details are read from (inputs, by sha256), and images of the pages the quotes cite. |

Text graphs (the full printed text) are not published. Printed text appears only as headings, labels, captions,
quotes in aspect graphs, the whole printed text of eligibility criteria that have an Activity link
(`ct:PrintedCriterionText`, transcript text added by program), and abbreviation entries, footnote marks and citation
numbers in notes graphs.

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
   program rule accepted it; `aiConfirmed` (test trees, objectives and endpoints) means only a second, independent AI
   reading confirmed it.
   Nothing AI-proposed is in the structure, context or notes graphs.
7. **Links to soa-tables.** An Activity link carries the Activity's qualified key (`ct:activityQualifiedKey`).
   `activity_keys.py` fails when the soa-tables name behind an Activity IRI has changed.
8. **Faults are shown.** A transcript is published with its failed checks in `checks.json` and its known shortfalls in
   `document_traits.csv` (collections root). It is not held back to look clean.
9. **Objectives and endpoints as printed.** A level, objective or endpoint label is words of the elements it is
   found in (`ct:foundIn`); a level is the printed words (for example "Primary - Part B Expansion", "SAFETY OBJECTIVE"),
   not a code. An endpoint is under the objective it is printed with, an objective under the level printed above it
   (where a level was read), a level under the level it is printed inside (a group heading under a band), in the
   same printing. A link placement is on an objective or endpoint of the unit the link was found in, and its
   quote is words of that entity's label. The Activity links themselves are not changed. Where the reader found the
   printed words that name an objective or endpoint ("Outcome Measures:", "Endpoints"), they are kept verbatim
   (`ct:roleLabel`) with their element (`ct:roleFoundIn`), only when they are words of that element.

## How to verify

`shacl_check.py` checks the published graphs against SHACL shapes, one row per violation:

    pip install rdflib pyshacl
    git clone https://github.com/kerfors/soa-tables-collections
    python3 shacl_check.py soa-tables-collections violations.csv [PID ...]

- `shapes/graph_shapes.ttl`, run on each published graph alone: element IRIs are `{file}/el/{local}` (1); a
  retired IRI has exactly one disposition (2); structure, context and notes graphs use only the listed vocabularies,
  hold no review status, quote or AI reason, and the structure graph has string literals only from a fixed list of
  predicates (3); every graph and generating activity names its 40-hex producer commit, crosswalks their from/to
  commits (5); every test tree line, Activity link, AI detail reading and override has its review status, an
  `autoAccepted` line names a program rule, an `aiConfirmed` line the AI check's verdict (6); Activity links and test
  trees carry one qualified key (7); objectives, endpoints and levels have one label, found-in elements and the
  printed parent kind, in the same printing; a placement is on an objective or endpoint (9).
- `shapes/link_shapes.ttl`, run on the union of a protocol's graphs and its soa-tables facts graph: every element
  IRI used outside a crosswalk is an element of the structure graph (4); a retired IRI is not minted again and its
  crosswalk path ends at elements (2); a placed link is an objective/endpoint link whose found-in unit holds an
  element of the entity (9); every Activity is a soa-tables `st:UnifiedActivity` (7); every accepted override is
  aligned at the structure graph's producer commit (4).

`cq_test.py` asks the same graphs thirteen competency questions (`queries/cq/`), for example "which eligibility criteria
name this Activity" or "which lines for this Activity has no person decided"; their answers are kept as tests.
`publish_gate.py` runs both before every publish.

Not checked by the shapes: that `{file}` is the SHA-256 of the PDF (hash the PDF), that the same input gives the same
graph (C6), no reuse over earlier builds (C9), the Activity names against earlier soa-tables releases
(`activity_keys.py`), and promise 8 (`checks.json` is JSON, not RDF).

## Not promised

- Completeness. Only aspects related to the soa-tables Activities are gathered, not the whole protocol content.
- Complete test trees. A tree is read from the pages where the Activity details were found and from the SoA
  footnotes; a test or qualification printed elsewhere is missed. The same test printed in two places gives two
  nodes; they are not merged.
- Objectives and endpoints as meaning. Levels, objectives and endpoints are what is printed, not estimands,
  analysis, or CDISC/USDM/M11 terms. A level printed as a heading in one printing and as a lead in the other may be
  read differently; the two printings are joined only by same label (`ct:samePrintedLabelAs`).
- The quote of each link in the Activity details graph. A link's own quote is kept only in its placement
  (`ct:quote`); the details graph keeps the quotes of the entry.
- That every element is right. Known faults are in the check reports and the backlog.
- That `aiConfirmed` lines are right. They rest on two AI readings only. A planned audit of 80 lines was stopped
  after 5 (all 5 right, 2026-12-11); no error rate is measured. For objectives and endpoints, a person checked
  all 184 lines of two protocols against the pages (NCT03402841, NCT04184622; 57 autoAccepted, 115 aiConfirmed,
  12 toReview; 2026-12-17): none wrong. Two protocols are not a measured rate for the other 33.
- A stable IRI when the printed start of an element changes between builds. The crosswalk says what became of it.
- The order of elements as identity. `ct:position` is layout order, not part of the IRI.
- Text graphs, or any service level. This is one person's experiment; there is no outside user yet.
