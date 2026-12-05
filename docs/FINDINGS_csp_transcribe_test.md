# Test: csp-transcribe on NCT04456686 (CPMP ISA OA01)

Date: 2026-12-04. Scratch build in the cloud session, no repo. Question tested: can the rest of a protocol be
transcribed as a second producer beside soa-tables, using DoCO/FaBiO, so that the combined graph can start USDM?

## Input

- `Prot_000.pdf`, fetched from the register's `source_url` (ClinicalTrials.gov). SHA-256 `58204278…07591f`
  equals `register.csv`, so File and Page IRIs are the same as in the published soa-tables graph.
- soa-tables graph `NCT04456686_facts.trig` at soa-tables-collections `bc62c54`.
- 40 pages: p1 registry cover page, p2–39 the ISA (printed pages 1–38), p40 an appended e-signature page.

## What was built

- `csp_transcribe/extract.py`: code, no model. Reads the text layer (pdfplumber) and writes a JSON document of
  record: front matter, sections, paragraphs, lists, table and figure boxes, redactions, TOC entries, each with
  physical pages and the ids of the text lines it holds. Layout rules are in the module docstring and in the JSON.
- `csp_transcribe/mint.py`: local ids from printed position (`s-5.1`, `s-5.2-h01`, `s-5.1-l01-m1000`,
  `s-1.3-t01`), per-kind counters, fails on collision.
- `csp_transcribe/rdf.py`: two named graphs under the same `{M}`:
  - structure `{M}/csp-text-v1` (3,459 triples): types, containment (`dct:isPartOf` + `ct:position`), pages,
    section numbers and titles, list markers, TOC entries, the SoA link. No body text.
  - text `{M}/csp-text-v1/text` (311 triples): paragraph, item and note text; raw layout text of untranscribed
    tables and figures; running headers. Local only.
- Every node has one `ct:` class plus standard types: `doco:FrontMatter`, `BodyMatter`, `Section`,
  `SectionLabel`, `SectionTitle`, `Paragraph`, `List`, `BibliographicReferenceList`, `TableBox`, `FigureBox`,
  `Footnote`, `TableOfContents`; `fabio:DigitalManifestation`, `fabio:Page`; `prov:Entity`.
- Counts: 99 sections (59 numbered, 3 unnumbered in the front matter, 37 sub-headings), 182 paragraphs,
  20 lists / 66 items, 11 table boxes, 1 figure box, 9 redactions, 56 TOC entries.

## The join with soa-tables

The §1.3 table box `s-1.3-t01` has `dct:hasPart` the soa-tables `SourceTable` `t01`. Rule: the box pages lie
inside the table's `firstPage`–`lastPage` and the table title equals the enclosing section title. The csp graph
points into soa-tables only; soa-tables is unchanged. The other 10 table boxes are `not_transcribed`.

## Checks

| Check | Result |
|---|---|
| C1 every content line in exactly one block | pass (976 lines) |
| C2 every page covered | pass (40) |
| C3 numbered labels in printed order, unique | pass (59) |
| C4 SoA box (pp 12–14) inside soa-tables t01 (pp 11–14); activity rows on 12–14 | pass |
| C5 printed headings vs TOC vs PDF bookmarks | 5 differences (below) |
| C6 rebuild gives identical sorted N-Quads | pass |

## Findings

1. **8.6 Biomarkers is redacted in print but not in the PDF metadata.** No heading 8.6 is printed (a large CCI
   block on p30); the TOC entry 8.6 prints "CCI" as its title; the bookmark still reads "8.6. Biomarkers → p30".
   Transcribed as printed: the redaction sits under 8.5 by reading order.
2. **Fourth-level headings are outside TOC and bookmarks** (6.1.1.1, 6.1.1.2, 9.4.2.1, 9.4.2.2). The template's
   TOC depth is 3. Printed headings are the only source for them.
3. **Physical and printed pages differ by one** (registry cover page). Both are kept: Page IRI = physical,
   `ct:printedPageLabel` = printed. TOC page numbers resolve through that label.
4. **The file of record is the registry's manifestation, not the sponsor's**: it adds a cover page (p1) and an
   e-signature page (p40, PPD redactions, no printed page number). Modelled as `ct:CoverPage` and
   `ct:AppendedPage` outside front and body matter. In FRBR terms: the same Expression, a registry Manifestation.
5. **Criteria carry printed identifiers** (`[1000]`–`[1009]`), so items are minted from them
   (`s-5.1-l01-m1000`). These numbers are where ISA criteria could later be related to master and DSA criteria.
6. **Redactions are structure**: 9 redaction nodes (7 CCI in the body, 2 PPD on p40) plus 1 inside a table
   (2.3.1). One redaction box (p31) has printed
   text beside it on the same line ("If there is"); the line accounting check caught it being swallowed.
7. **DoCO has no list item class.** Items are `ct:ListItem` only. DoCO also has nothing for a cover page, an
   appended page, a redaction or a TOC entry; these are `ct:` classes.

## Limits of the test

- Layout rules are tuned on one Lilly template. The confidentiality box on p2 comes out as paragraphs; the
  unruled two-column table on p38 comes out as a sub-heading and paragraphs; run-in bold labels (synopsis
  "Disclosure Statement:") stay inside the paragraph.
- Sentences are not split; paragraphs are the unit.
- No SHACL shapes yet; no closed-list schemes yet (`ct:TranscriptStatus-*` concepts are emitted without a
  scheme file).
- Namespaces are provisional: File/Page under the soa-tables base, terms under `csp-transcribe/id/terms/`.

## Next step (USDM)

A minimal USDM producer that reads only the combined graph for this protocol: study identity and amendment from
the title-page paragraphs, eligibility from the criteria items, the SoA from soa-tables; emits USDM with
`prov:wasDerivedFrom` to transcript nodes, and lists transcript nodes no USDM instance derives from
("not carried").

---

# Step 2: minimal USDM producer on the combined graph (2026-12-04)

`usdm_producer/produce.py` reads only the three graphs of this file (csp-text structure and text, soa-tables) and
writes USDM 4.0.0 JSON, a mapping log (one row per attribute set or left out, with rule and source IRIs) and a
provenance graph `{M}/usdm-v1/prov` (`<{M}/usdm-v1/{usdm id}> prov:wasDerivedFrom <transcript node>`, 203 links).
Same rules as the REMAP-CAP Step 3 pattern: a value only where printed or computed by a stated rule; a required
attribute with no source left out and logged; DDF codes checked against `USDM_CT.xlsx` (DDF-RA v4.0.0), NCIt codes
from a verified list (C15601 Phase II Trial looked up 2026-12-04). USDM ids come from transcript local ids;
a rebuild gives identical JSON and log.

## What it carries

- Study `H0P-MC-OA01` (ISA Number), StudyVersion `(a)` with rationale from "Overall Rationale for the Amendment".
- Identifiers: ISA number (sponsor scope) and NCT04456686 (from the registry cover page, ClinicalTrials.gov scope).
- Titles: official (ISA Title) and acronym (OA01). Phase: Phase II Trial. Design rationale: §4.1 paragraphs.
- Document `Intervention-Specific Appendix (ISA) for LY3016859: H0P-MC-OA01(a)`, version (a), Approved,
  approval date 2020-03-27.
- Eligibility: 10 criteria `[1000]`–`[1009]`, inclusion/exclusion from section 5.1 / 5.2, text from the items.
- Schedule from soa-tables: 24 activities, 9 encounters (V3 … V803, ED), 4 epochs from the printed Epoch row,
  9 scheduled activity instances holding all 96 printed X cells, one timeline (V3 … V803 in printed order, ED
  outside the sequence).

## Validation (usdm-rdf notebook 60, unchanged, via the existing runner script)

106 objects, 216 cross-references, 0 dangling; terminology conforms; structural: 18 MinCount violations.
**All 18 equal the logged required gaps; the validator found nothing the log did not already state.**

| Missing required attribute | Why |
|---|---|
| Organization identifier / scheme (2 orgs), sponsor type | not printed |
| StudyDefinitionDocument type, templateName, language | not printed (an ISA calls itself an appendix) |
| GovernanceDate geographicScopes | not printed |
| StudyDesign arms, studyCells | source tables (synopsis, 6.1) not transcribed |
| StudyDesign population, model | includesHealthySubjects and intervention model not printed |
| StudyEpoch type (4) | needs a reading against the SDTM Epoch codelist |
| ScheduleTimeline entryCondition | not printed |

Also logged, not emitted: StudyAmendment (changes are in the untranscribed summary-of-changes table; scope and
coded reason not printed); objectives/endpoints (untranscribed §3 table); legal address (printed as one line,
USDM Address needs parts).

## Not carried (`{pid}_not_carried.csv`)

Content nodes no USDM instance derives from, by class:

| Producer | Class | Carried | Not carried |
|---|---|---|---|
| csp-text | Paragraph | 13 | 169 |
| csp-text | ListItem | 10 | 56 |
| csp-text | TableBox | 1 (SoA) | 10 |
| csp-text | BoxNote / FigureBox | 0 | 12 / 1 |
| soa-tables | UnifiedActivity / UnifiedColumn / ConsolidatedCell | 24 / 9 / 96 | 0 |
| soa-tables | ColumnPropertyValue | 18 (epoch, visit) | 18 (week, window) |
| soa-tables | UnifiedAnnotation (footnotes) | 0 | 19 |

Plus 9 redactions (content the document does not give). Sections 2, 3, 6–11 carry nothing as structured USDM.

## Findings (step 2)

1. **The schedule carries completely, the rest mostly not.** Every printed SoA activity, visit and X cell lands
   in USDM; outside the SoA, 23 of 248 paragraphs and items are carried (title page, amendment rationale, §4.1,
   the criteria).
2. **Arms, interventions, objectives and the amendment changes are blocked by the transcript, not by USDM**:
   their sources are table boxes still `not_transcribed`. Transcribing tables is the next transcript step.
3. **Gaps that are USDM's, at this level**: SoA timing (week, window) needs an anchor and type the table does
   not state; SoA footnotes have no home at cell level; the ED column has no place in a sequential timeline;
   a one-line address has no home.
4. **Gaps that are the document's**: organization identifiers, document template and language, geographic scope,
   population flags, intervention model, timeline entry condition. A validator reads these as errors; the mapping
   log says why they are absent.
5. **"Early Discontinuation" is printed in the Epoch row**, so the rule makes it an epoch: a transcript-faithful
   result that a USDM modeller would not choose. A decision, not a rule.
6. **Readings are explicit**: amendment rationale as StudyVersion rationale, ISA title as official title,
   interventional from "Randomized, Placebo-Controlled". Each is a mapping-log row a reviewer can reject.
7. Not carried here means not carried **as structured USDM**. USDM narrative content could hold every paragraph
   as text (as the CPMP USDM v2 does); that would hide, not close, the gaps above.

## Files

`usdm_producer/produce.py`, `usdm_producer/not_carried.py`; `out_usdm/`: `NCT04456686_usdm.json` (contains
protocol text: local), `NCT04456686_mapping_log.csv`, `NCT04456686_usdm_prov.trig`, `NCT04456686_not_carried.csv`,
`validation/` (executed notebook 60, `shacl_findings.csv`).

---

# Step 3: USDM as a graph with usdm-rdf (2026-12-04)

`usdm_producer/to_rdf.py` converts the USDM JSON exactly as usdm-rdf notebook 60 does (cell 4): the study object
gets the context from `usdm_v4.context.jsonld` (usdm-rdf `b26af25`, read only) and is parsed as JSON-LD with
BASE_IRI `{M}/usdm-v1/`. The result is kept as named graph `{M}/usdm-v1` in `NCT04456686_usdm.trig`: 630 triples,
106 typed `usdm:` instances (the same counts the validator built). Checks: every subject is under BASE_IRI; every
subject of the provenance graph (79) is a typed USDM instance in it.

The store now holds four graphs for one file: csp-text structure, soa-tables, USDM, USDM provenance
(the csp text graph stays local). `queries_usdm/` crosses all of them:

- `05` USDM Activity -> printed SoA row -> physical and printed page (24 rows, e.g. `Activity_u-t01-r015` WOMAC,
  row `t01-r015`, physical p13, printed p12).
- `06` USDM eligibility criterion -> category code -> printed marker, section, sub-heading, page (10 rows).
- `07` per scheduled instance: encounter, epoch, USDM activities and the printed X cells behind them; the two
  counts agree for all 9 encounters.
- `08` provenance coverage per USDM class: every instance carrying a value from the document has a link; only
  value objects (25 Code, 1 AliasCode) and the derived timeline exit have none. A code is traced through the
  attribute that holds it (mapping log), not on its own.

Note: usdm-rdf names an inherited attribute after the class that declares it (`usdm:ScheduledInstance-epochId`,
not `ScheduledActivityInstance-epochId`); queries must use the declaring class.

---

# Step 4: second protocol, NCT04304508 (Bayer, BAY 2433334, PACIFIC-STROKE) (2026-12-04)

Chosen for difference: other sponsor and template, 87 pages, PDF bookmarks (153), two soa-tables tables (main SoA
pp 12–13; subsidiary "Table 1–1 PK, PD and Biomarker Sampling" p15). SHA-256 equals the register. Same three steps.

## What broke, and how it was fixed (by generalising, no Bayer special case)

| Broke | Lilly assumption | Generalised rule |
|---|---|---|
| no printed page labels found | bare page number in the footer | running header = top-zone lines repeating on ≥40% of pages; page label from "Page N of M" or a bare footer number |
| registry cover not recognised | cover in another font | also: page 1 without the running header |
| numbered headings missed | "1.3." with a dot | dot optional ("1.3 Schedule …") |
| sub/superscripts as blocks | — | a small (<75%) line of ≤2 words inside a paragraph is inline |
| TOC entries and bookmarks unparsed | dot after the number | dot optional (extractor and check) |
| a page with only SoA footnotes "uncovered" | — | table notes record their page |
| C4 compared all rows with one table | one SoA table | per table box |
| table caption read as a sub-heading | — | bold "Table/Figure <label with a digit> …" before a box is its caption; link rule matches caption or section title |
| criteria a./b. read as criteria | flat lists | list items carry `ct:indentLevel` (rank of printed indent) |

The USDM producer had OA01's template in code. Template knowledge moved to rule tables (to be reviewed by Kerstin):
`rules/title_page_fields.csv` (printed field label → target; "ISA Number" and "Protocol Number" → protocol number),
`rules/section_roles.csv` (heading **title** → role; design rationale is §4.1 in OA01 and §4.2 in Bayer),
`rules/phase_values.csv` (printed phase → verified code; "Phase 2b" → C49688 Phase IIb Trial, looked up 2026-12-04).
Per-protocol calls moved to `decisions/{pid}.json` (out-of-sequence visits: OA01 "ED", Bayer "12a"; status
proposed, not reviewed). Also added: values printed under a label line (Bayer "Protocol Title:" + paragraph);
version from the running header when the amendment number is "not applicable"; SoA group headers →
`Activity.childIds`; sub-item markers kept in criterion text; main SoA by `st:tableType main_soa`.

After the changes OA01 gives the same checks and the same validation result (18 findings, all logged).

## Results side by side

| | OA01 (Lilly ISA) | 19766 (Bayer) |
|---|---|---|
| Transcript checks C1–C4, C6 | pass | pass |
| C5 headings / TOC / bookmarks | 5 differences (8.6 redacted; 4 level-4 headings outside TOC) | 1 difference (8.1.1.1.1 not in TOC); 134 headings agree on title and page |
| Numbered sections / content lines | 59 / 976 | 135 / 3,484 |
| soa-tables tables linked | 1 of 1 | 2 of 2 (one by caption) |
| USDM objects / cross-refs / dangling | 106 / 216 / 0 | 171 / 298 / 0 |
| Validator findings / not in mapping log | 18 / 0 | 15 / 0 |
| Criteria | 10 (flat) | 26 (7 incl., 19 excl.; sub-items nested) |
| Activities / encounters / placements | 24 / 9 / 96 | 27 (5 group headers, 22 children) / 14 / 78 |
| Paragraphs + items carried | 23 of 248 | 49 of 828 |

## Findings (step 4)

1. **The architecture held unchanged; the extraction rules needed generalising.** Nine layout rules broke on a
   second template, each fixable in a general way, and the checks (line accounting, page coverage, label order,
   SoA link, rebuild) found every problem. A third template will break others; the checks are what make that safe.
2. **Template knowledge belongs in reviewed tables, not code.** The ISA is the outlier: Bayer prints the standard
   field names ("Protocol Number", "Protocol Title"), Lilly's ISA prints "ISA Number", "ISA Title". Matching by
   heading title, not section number, is required (design rationale §4.1 vs §4.2).
3. **Schedule cells USDM cannot take by rule** (all logged, none forced): 26 "← continuously →" cells (adverse and
   outcome events across visits), 4 study-part cells with their own windows ("A,B (±7)"), 1 "no intake"; and the
   whole subsidiary PK table (sampling times relative to dose) needs a second, anchored timeline.
4. **The sponsor is not one organization in Bayer's title page**: "Bayer AG" (non-US) and "Bayer HealthCare
   Pharmaceuticals Inc." (US territory) are printed inside the address lines. Not split by rule; so the protocol
   number has no organization to scope it, and is logged, not emitted.
5. **Same gap pattern in both**: what USDM requires and the documents do not print (organization identifiers,
   document template and language, geographic scope, population flags, epoch type codes, timeline entry
   condition), and what sits in untranscribed tables (arms, interventions, objectives). Bayer prints intervention
   model ("Intervention Model: Parallel") in its synopsis, not on the title page: a candidate for the rule table.
6. **Bayer's version comes from the running header** ("Version 1.0"), since its amendment number is "not
   applicable": furniture text is evidence too.

---

# Step 5: vocabulary decision applied (2026-12-04)

`claude/decision_transcript_vocabulary.md`, accepted: soa-tables B33 conventions, d2d's element set and checks, no
IAO/BFO at transcript level. D15 (namespace of own terms) open; `ct:` stays provisional.

## What changed in the transcript
- **LabelledItem** (`ct:label` in the structure graph, `ct:text` in the text graph): a line starting with "Label:"
  printed bold (colon included) with a value on the line; or a label-line heading ending in ':' that holds exactly one
  paragraph ("value under label line", Bayer "Protocol Title:"). A labelled item ends a label-line heading. OA01 16,
  Bayer 17 (incl. synopsis "Disclosure Statement:", "Intervention Model:", "Primary Purpose:").
- **ListLead**: a paragraph directly followed by a list, as an additional class.
- **Nesting**: a sub-item `dct:isPartOf` its item (printed indent); ids under the parent (`s-5.1-h02-l01-m2-ma`).
  `ct:indentLevel` removed. Bayer's repeated "a." markers are no longer a minting note: they are siblings under
  different criteria.
- **withinSection** on every element (nearest enclosing section, sub-headings included).
- **Anchors** (Web Annotation, text graph): per element and page, `oa:FragmentSelector` "page=n" refined by
  `oa:TextQuoteSelector` `oa:exact`; selector nodes are IRIs under the anchor, so rebuilds stay identical.
  OA01 412, Bayer 1,257 anchors. `ct:textNormalization ct:whitespaceCollapsed` on the transcription.
- **Dropped**: SectionLabel / SectionTitle nodes (number and heading stay as `dct:identifier`, `dct:title`).
- `ct:pageLabel` on Page (was `printedPageLabel`; TOC entries keep their printed page reference).
- Inline sub/superscripts are concatenated, no inserted character (an underscore had been added before: removed).

## New check: C7 verbatim against an independent text layer (pypdf)
Compared with all whitespace and private-use glyphs removed (the extractors space words and decode Symbol bullets
differently). Lines outside table/figure boxes: OA01 7 of 732 not found, Bayer 57 of 2,950. All classified:
| | OA01 | Bayer |
|---|---|---|
| redaction label set inline ("…CCI") | 5 | 14 |
| every word on the page, order/position differs (sub/superscripts, two-column lists) | 2 | 38 |
| **unmapped glyphs (`\x00`) where formulas are set over text** | 0 | **5** (pp 52–55, the MCP-Mod dose-response models) |
The last row is a real transcript defect: the text layer there is garbled. Lines with unmapped glyphs are now review
items (Bayer 18). C7 is reported, not a gate, until the transcript uses content-stream order as d2d's check did.

## Producer and outputs
- Reads LabelledItems for title-page fields; plain "Label: value" paragraphs (not printed bold, e.g. OA01 "Approval
  Date: 27-Mar-2020 GMT", "Master Protocol IND: 144915") are read by a logged producer rule. Criteria from nesting.
- A role heading that became a LabelledItem ("Overall Rationale for the Amendment:" + one paragraph) is matched by its
  label too; the first re-run had lost OA01's version rationale this way, caught by comparing with the earlier USDM.
- Result: **OA01 USDM identical** to step 4; **Bayer differs only in criterion ids** (marker-based now). Validator 18 /
  15 findings, all logged; 630 / 1,004 USDM triples; all transcript checks C1–C4, C6 pass; all eight queries run
  (two updated for `ct:pageLabel`; query 05 pairs each Activity with its own printed row, since a group header now
  also derives from its children).

---

# Step 6: breadth run, transcript step on all 45 soa-tables protocols (2026-12-04)

Every register protocol with a soa-tables graph (45; 6 collections, Lilly CPMP, Bayer, Roche, Sanofi, Pfizer, AZ,
Alexion, BMS, Allergan, Novartis, CDISC Pilot …). Files of record downloaded from the register's source URLs:
**45 of 45 SHA-256 match**. Transcript step only (no USDM); checks C1–C5, C7 (C6 skipped). Results:
`breadth/summary.csv`, `breadth/results.csv` (no protocol text).

## Three rounds
| | round 1 (as built for OA01 + Bayer) | round 2 | round 3 (final) |
|---|---|---|---|
| extraction completes | 26 / 45 (14 duplicate section ids, 5 crashes) | 45 / 45 | 45 / 45 |
| C1 every line in exactly one block | — | 31 | **37** |
| printed page numbers found (≥80% of pages) | — | 15 | **36** |
| ≥ 20 numbered headings found | — | — | **39** |
| printed headings agree with TOC (title and page) ≥ 90% | — | — | **23** (≥ 75%: 27) |
| C1 pass, ≥ 20 headings and ≥ 90% agreement | — | — | **19** |
| all soa-tables tables linked to a table box | — | — | 19 (none linked: 19) |

OA01 and Bayer were byte-identical after every change (regression check).

## What broke, and the general rules added
1. **Duplicate section ids (14)**, caught by minting. Causes: TOC not recognised (TOC lines taken as headings);
   numbering restarting inside an appendix or embedded document (RECIST, ADAS-Cog items, a COVID appendix);
   section headings quoted later in a changes appendix. Rules: a dot-leader line is a TOC entry wherever printed, a
   line directly before one is its wrapped first half, a "Table of Contents"/"Contents" heading opens the TOC
   whatever came before; **numbering scopes**: a number that neither continues nor exceeds the current numbering
   starts a scope under the current section (minted `s-16-n1`), logged as a review item (10 protocols).
2. **Crash (5)**: inline sub/superscript rule on a TOC wrap. Bug, fixed.
3. **Whole documents swallowed by the TOC (5)**: headings in body-size type never ended the TOC (the size rule held for
   Lilly and Bayer only). Rule: a numbered heading with no dot leader on its line or the next ends the TOC. Lines
   lost this way (up to 8,413 in one protocol) were caught by C1: pending TOC wraps were overwritten; now kept.
4. **Page numbers in many formats**: "Page 13", "13 of 74", "12 of 103", "13 (111)", "12/Protocol …",
   "Version 9 12", "LY3298176 12", in headers or footers, not always on the last line. Rule: **the page number is
   the number in a running header/footer line that rises by one per page** (offset to the physical page constant
   on most pages); header and footer zones both; spaces removed before reading numbers.
5. **Letter-spaced text layers** (several Lilly CPMP files: "C O N FI D E N TI A L"): per page, when most alphabetic
   tokens are one letter, re-extract with a wider character tolerance.

## What the remaining weak cases are (18 below the bar)
- **Text layer problems the transcript cannot fix**: rotated pages read backwards ("ksidroN": NCT03548935,
  NCT03548987); lines with unmapped glyphs (`\x00`, formulas set over text) in 4 protocols, review items
  (NCT03861273 98 lines, NCT04304508 18, NCT03548935 9, NCT03548987 4); glyphs with no Unicode mapping printed as
  "(cid:…)" in 6 protocols (NCT04323098 5,352 lines, NCT01847274 200, NCT04730349 188, NCT03548935 78,
  NCT03548987 29, NCT04557384 1), counted here, not yet review items.
- **Heading styles not recognised**: unnumbered headings, headings not bold, numbers in another form (NCT03693430
  and NCT05259917 find no numbered headings although their TOCs list 93 and 110 entries; NCT01797120 finds 2).
- **No page-number pattern found** (2: NCT02291289 Roche "Version 9 12" in some pages only, NCT04323098 423 pages),
  so TOC page references cannot be resolved there.
- **CPMP ISAs where the heading/TOC comparison is low** (NCT04874636, NCT04707157, NCT05177094 …): TOCs shorter
  than the printed headings or redacted; to be read case by case.
- SoA link: 19 protocols link no soa-tables table, mostly because the table box was not found where soa-tables
  says the table is (tables without ruling lines; continuation boxes split) — the link rule needs the table
  pages, not ruled boxes.

## Findings (step 6)
1. **The checks scale.** Every failure in 45 protocols was caught by a check (minting, C1 line accounting, C3,
   C5), never as silently wrong output. Without them, round 1 would have produced 26 "successful" transcripts, 5 of
   them missing thousands of lines.
2. **The layout rules generalise when they read evidence, not appearance.** The fixes that moved most were rules
   about what a printed element *is* (dot leaders make a TOC entry; a number rising per page is the page number;
   a non-continuing number starts a scope), replacing rules about how it *looks* in one template (font size,
   bottom line, a dot after the number).
3. **About 19 of 45 protocols transcribe cleanly today, about 40% of a varied public corpus**, after five general
   rules. The rest split between text-layer problems (needing OCR-like handling or rotation) and heading styles
   still to be generalised.
4. **Two of my earlier statements were wrong and corrected here**: NCT03693430 and NCT05620563 do have text layers
   (one sampled page was an image).

---

# Step 7: table probe, all non-SoA tables in OA01 and Bayer (2026-12-04)

Question: for ruled tables, does code-only cell transcription with checks hold, or does it need soa-tables' model
extraction and review? `csp_transcribe/tables.py`: cells from the ruling lines (pdfplumber table finder), per table
box of the transcript; provisional classes `ct:TableRow`, `TableColumn`, `TableCell`, `RowGroup`, `CellGroup`,
`FramedText` (final home: an extension of soa-tables, D10, to decide). Cell text and anchors in the text graph.

## Results
- Boxes: OA01 10, Bayer 20 (SoA tables excluded). **10 of Bayer's boxes are framed headings, not tables** (appendix
  10.3: "Events Meeting the AE Definition" …): one row, one non-empty cell, one line → `FramedText`.
- Checks per table: T1 every character in the ruled area in exactly one cell; T2 grid consistent and every row
  covering every column once (rowspans counted); T3 cell text on its page in the pypdf layer; T4 same column count
  on continuation pages. **All pass except Bayer Table 4–1** (doses), where a redaction box covers part of the header:
  T1 100/105 characters, T2 one header row covering 6 of 8 columns — a correct failure.
- Continuations joined (OA01 amendment table pp 4–5, repeated header marked; Bayer Table 3–1 pp 23–24; NIHSS pp 78–82).

## What had to be read as evidence, not appearance
1. **Ruling fragments**: OA01's two-column objectives table has six grid columns; spans (`c0x3`, `c3x3`) carry it.
2. **Band rows** ("Primary", "Tertiary/Exploratory"): ruling fragments split them into several empty cells, so the
   rule is "one non-empty cell, printed bold, the others empty", not "one spanning cell". Band wins over header.
3. **Groups inside a cell**: Bayer's endpoint cells hold bold sub-labels ("Primary Efficacy Endpoint", "Secondary
   Efficacy Endpoint", "Exploratory Safety Endpoints") each heading its own bullets → `CellGroup` + items. A first
   version glued labels onto the previous item.
4. **Uncaught error class**: tables without horizontal rules between wrapped header lines (Bayer synopsis interventions
   table) are split into one row per printed line; the grid is self-consistent, so T1–T4 cannot see it ("administration",
   "Total planned" read as band rows).

## USDM: objectives and endpoints from the tables
Rule tables added: `objective_endpoint_levels.csv` (printed word → objective and endpoint level codes, DDF value sets
C188725 / C188726; "Tertiary" read as exploratory, a logged reading), `table_columns.csv` (header text → column role),
section role "Objectives and Endpoints" (numbered section only; the synopsis restates it).
Mapping rules (logged): one Objective per data row, level from the band; one Endpoint per bullet item, **level from its
cell group label when there is one, else from the band**; a cell without bullets is one Endpoint; a cell lead
("Assessment of") is prefixed to each item (reading).
- OA01: 3 objectives (exploratory), 5 endpoints (the kidney endpoint as 3).
- Bayer: 3 objectives (2 primary, 1 exploratory), 23 endpoints: under the first primary objective 1 primary + 7
  secondary efficacy endpoints; under the second 1 primary + 5 secondary + 6 exploratory safety endpoints.
- Validator: OA01 18 → 23, Bayer 15 → 38 findings; **all new findings are Endpoint.purpose** (required, not printed),
  all in the mapping log; 0 dangling; USDM graph 710 / 1,264 triples, every provenance subject typed.
- Carried: list items OA01 10 → 13, Bayer 33 → 60; table cells 6 of 183 / 6 of 219 (the rest are transcribed tables
  not yet mapped: interventions, risks, lab panels, scales).

## Findings (step 7)
1. **Code-only cell transcription holds for ruled tables in these two templates**, with checks that catch the
   failures that matter (a redacted header) and one class they cannot (missing row rules).
2. **The objective/endpoint mapping needed the cell's inner structure**: in Bayer, one row's endpoint cell holds
   endpoints of three levels. A row-level or band-level reading would have mislabelled 18 of 23 endpoints.
3. **Arms and interventions are now transcribed but not mapped** (6.1 tables); the producer still logs them as
   untranscribed because the transcript's table box status was not updated by the probe. Next mapping candidate.
4. Breadth is untested for tables: two protocols only. The breadth run's 19 clean protocols are the next test set.

---

# Step 8 — Table breadth on the 19 clean protocols

`tables_breadth.py` re-runs `run.py`, the table step and the objectives/endpoints mapping on the 19 protocols from
step 6 that are clean (C1 true, ≥20 numbered sections, heading agreement ≥0.9). Output: `breadth_tables/summary.csv`
(no protocol text). Code and rules unchanged from step 7 except: `oe.py` reads the level from a band in any form
(bold or plain, one cell or one per column) or from a level word first in the objective cell; section titles are
matched case-insensitively; two section roles added ("Objectives, Estimands, and Endpoints", "Objectives, Endpoints,
and Estimands"). OA01 and Bayer USDM output verified byte-identical after the change.

## Results
- **Tables**: 272 transcribed (plus 11 framed text boxes). All four checks pass on 257 (94.5%):
  T1 266, T2 267, T3 271, T4 265. 10 of 19 protocols pass on every table. 112 band rows, 20 cell groups.
- **Objectives/endpoints in USDM**: 8 of 19 protocols, 30 objectives, 60 endpoints.

| Protocol | Objectives | Endpoints | Level printed as |
|---|---|---|---|
| NCT03861273 | 11 | 15 | band, one per column |
| NCT04304508 (Bayer) | 3 | 23 | band + cell groups |
| NCT04456686 (OA01), NCT04476108, NCT04529096 | 3 each | 5 each | bold band |
| NCT04573309 | 3 | 3 | level word in cell; 12 rows have no level printed → not carried, logged |
| NCT05176314, NCT05324124 | 2 each | 2 each | band |

## Why 11 protocols give no objectives — three printing patterns
- **A. One table in an objectives section** — mapped (the 8 above).
- **B. Prose, one subsection per level** (heading "Primary Objective(s)", paragraph or list below):
  NCT01847274, NCT02107703, NCT02701985, NCT03283098, NCT03739203, NCT03817853, NCT04320615.
  In NCT03283098 and NCT03739203 the endpoints are in a **separate section**
  (10.1.1 Study Endpoints, 6.2 Efficacy Endpoints), so the objective–endpoint link is not printed next to the
  objective. Variant: NCT03402841 has one table per level subsection under "STUDY OBJECTIVES" (role not matched).
- **C. Section present, content redacted**: NCT05620576, NCT05630196 — section 3 holds one paragraph and a
  redaction element. Correctly 0; nothing to map.
- NCT04557384: no section with "objective" in its title; endpoints only in 9.4.x (statistics).

## What broke and was fixed
- NCT03861273 first gave 0: my rule-table append wrote the new titles **unquoted**, and they contain commas, so the
  CSV row parsed wrongly. Quoted with `csv.writer`. A rule-table error looks like "section not found" — the rule
  files need a load check (row has exactly the expected columns).

## Findings (step 8)
1. **Cell transcription generalises**: 94.5% of 272 tables pass all checks across 19 protocols from four
   collections, without new rules for tables. The failures are T4 (column count changes on a continuation page)
   and T1/T2 (redaction or merged headers), as in step 7.
2. **The level is printed in three places** (band in one cell, band in every column, word in the cell) and
   sometimes not at all (NCT04573309, 12 rows). A protocol that does not print the level gets no level, by rule.
3. **The objective–endpoint link is a layout fact, not a given**: in pattern A the row carries it; in pattern B it is
   carried only when objectives and their endpoints sit in the same subsection; when endpoints are in a separate
   section, linking them is a reading, not a transcription. This is the main gap for USDM objectives from
   pre-M11 protocols.
4. **Rows split across a page break** (NCT03861273 p 33→34: a row with an empty objective cell continues the
   previous row's endpoints) and endpoint cells with a lead plus `o` sub-items are not yet handled: 3 of its 11
   objectives have no endpoint. Not reviewed against the PDF.
5. Report column `oe_section` in `summary.csv` uses an exact title match, so it is empty for upper-case titles
   (reporting only; the mapping uses the case-insensitive match).

## Next candidates
- Page-split row join (row whose first cell is empty on a continuation page → append to previous row).
- Pattern B mapping: objectives from level subsections; endpoints only where in the same subsection.
- Load check for rule CSVs.

---

# Step 9 — broken text layer, NCT04323098 (BioMarin 270-303): AI step or code? (2026-12-04)

Question: when the text layer is broken, can AI page reading replace it, and how is the result verified when
the checks (T1/T3, C7) compare against that same text layer? Files: `cid_test/` (decoder, verifier, glyph sheet).

## What is broken
423 pages; pp 127–267 (141 pages, an embedded amendment with its own page numbers "270-303 Amendment 1 Page n" —
the reason step 6 found no page-number pattern) print as "(cid:n)". Three Identity-H subset fonts have **no
ToUnicode, and the embedded font files have no cmap and no post table**: no character names anywhere in the file.
`KEBCDK+TimesNewRoman` 268,916 glyphs (body), `KEBCDJ+ArialMT` 8,178 (one line per page), Calibri 43, Wingdings 4.

## The test: three independent sources
1. **Code, offset rule**: body glyph id = ASCII code − 29 for 32–126 (the glyph ids follow the original font's
   order). 99.8% of body glyphs.
2. **AI reading of shapes, for what the rule cannot give**: 12 non-ASCII glyph ids rendered from the embedded
   outlines and read (ñ § ® ± ≤ ≥ … – — “ ” ’). The **standard Mac glyph order, the obvious code-only guess, is
   wrong for 6 of 12** (it gives "œ" where the document prints en dashes). The DocuSign line was read from the page
   image: one identical 58-glyph sequence on all 141 pages, 29 glyphs, one-to-one with the characters read.
3. **Independent check: tesseract OCR** of each page image, compared as word bags (words of ≥3 letters/digits).

| | pages | decoded/layer words found in OCR | OCR words found in layer |
|---|---|---|---|
| baseline, intact layer (pp 96–126) | 31 | 99.4% | 99.0% |
| decoded (pp 127–267) | 141 | **98.3%** | 95.6% |

The words only in the decoded layer are the same classes as in the baseline: OCR misreads of "AAV5", "hFVIII",
"FVIII", and footnote letters joined to words ("testsb", "21f"). **No decoding error found.** The lower OCR-side
figure is the DocuSign line (not yet applied in the verifier) and OCR noise on table marks. Decoded p128 matches the
page image line by line, including ’.

Also found: pp 170–184 set their text rotated 90° on an upright page; decoding is unchanged, only reading direction
(coordinates rotated before word building; OCR image rotated).

## Findings (step 9)
1. **The defect was an encoding, not missing text.** Code recovers 99.8% deterministically once the rule is known.
   The AI step was small and closed: name 12 glyph shapes and read one header line. Its output is a table, stored and
   reviewed once, then applied by code — so the rebuild stays deterministic (C6).
2. **AI was needed exactly where code would have guessed**: the standard glyph order looks authoritative and is
   wrong for half the non-ASCII glyphs. Evidence (the glyph outline) beats a plausible default.
3. **Verification without the text layer works by agreement of independent extractions**: decoded layer vs OCR,
   measured against the same comparison on intact pages of the same file. Agreement at baseline level is the pass
   criterion; residual differences must fall in the baseline's classes. Whole-page AI transcription would be the
   third source, not the first.
4. **Generalised pattern for the AI/code split**: AI proposes a mapping or reading for a closed set (glyphs, a
   header, later: unruled table structure); code applies it; checks verify against an independent source; the
   mapping is a recorded, reviewable artifact with provenance.

## Not done
- Decoder not integrated into `extract.py` (would be a per-file font map in `decisions/{pid}.json`, applied at
  character level before line building). Calibri (43) and Wingdings (4) glyphs not read.
- The other "(cid:)" protocols (NCT01847274, NCT04730349, NCT03548935, NCT03548987, NCT04557384) not checked for
  the same pattern.
