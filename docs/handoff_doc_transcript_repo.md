# doc-transcript — what to take into the repo

Date: 2026-12-05 (supersedes `handoff_csp_transcribe_repo.md` of 2026-12-04; content the same, naming decided).
Distilled from the test (`FINDINGS_csp_transcribe_test.md`, steps 1–9) and the accepted vocabulary decision
(`DECISION_transcript_vocabulary.md`). USDM left out: it is one consumer, not the purpose.

## 0. Naming (decided 2026-12-05)
- Repo and Claude Project: **doc-transcript** (singular: the repo holds the method — vocabulary, code, checks;
  instances live in the collections repo). Working name before: csp-transcribe.
- Document type is one level down, in the producer segment: `csp-text-v1` for protocols (later e.g. `sap-text-v1`).
- Existing repos keep their names. In hindsight soa-tables-collections is the shared corpus (`doc-collections`)
  and file identity belongs to it; renaming would break published IRIs under `kerfors.github.io/soa-tables/`.
  Instead: document in both READMEs that the File/Page base is the shared corpus identity, under soa-tables for
  historical reasons. This closes the "File/Page base" item.
- Own-terms namespace (D15): proposed `https://kerfors.github.io/doc-transcript/id/terms/` — still to confirm;
  the code emits the provisional `csp-transcribe/id/terms/`.

## 1. Purpose and scope
A checked, addressable transcript of each document as RDF, beside soa-tables: what is printed and where,
nothing interpreted. The SoA stays in soa-tables; doc-transcript covers the rest and links to it.
Out of scope: clinical meaning, USDM/M11 mapping (separate consumers that point into the transcript).

## 2. Relation to soa-tables-collections
- Input from the collections repo: `register.csv` (file of record, source URL, SHA-256), the soa-tables TriGs.
  The transcript runs only on a file whose SHA-256 equals the register (45/45 matched in the test).
- soa-tables is not changed; transcript graphs point into it (`dct:hasPart` from a table box to a `SourceTable`).
- To decide: whether structure graphs are published in the collections repo next to the soa-tables facts, or in
  doc-transcript. Text graphs are never published.

## 3. Identity (shared with soa-tables)
- File `https://kerfors.github.io/soa-tables/id/sha256/{hex}` = `{M}`; Page `{M}/page/{n}` (physical page).
- Producer segment `{M}/csp-text-v1/{localId}`; graphs: structure `{M}/csp-text-v1`, text `{M}/csp-text-v1/text`.
- Local ids from printed position: `s-5.1`, `s-5.2-h01`, `s-16-n1` (numbering scope), items from printed markers
  (`s-5.1-l01-m1000`), nested items under their parent, tables `s-3-t01`, rows/cells under the table.
- Minting fails on collision. Rebuild gives identical N-Quads (selector nodes are IRIs, no blank nodes).

## 4. Vocabulary (accepted D1–D14; D15 see section 0)
- soa-tables B33 convention: one own class per node plus standard types (DoCO, FaBiO, PROV, DCT).
- FaBiO: `fabio:DigitalManifestation` (file), `fabio:Page`. DoCO: FrontMatter, BodyMatter, Section, Paragraph,
  List, TableBox, FigureBox, Footnote, TableOfContents, BibliographicReferenceList.
- Own terms where DoCO has nothing: ListItem, ListLead, LabelledItem, CoverPage, AppendedPage, Redaction,
  TocEntry, nesting via `dct:isPartOf` + `ct:position`, `ct:withinSection`, `ct:pageLabel`.
- Tables (provisional, home to decide — soa-tables extension or own): TableRow, TableColumn, TableCell, RowGroup
  (band), CellGroup, FramedText; colSpan/rowSpan, isHeader/isRepeatedHeader.
- Anchors in the text graph: Web Annotation, `oa:FragmentSelector` page=n + `oa:TextQuoteSelector`;
  `ct:textNormalization ct:whitespaceCollapsed`.
- No IAO/BFO at transcript level.

## 5. Producer
Pipeline: `extract` (pdfplumber text layer → JSON record) → `mint` → `rdf` (two graphs); `tables` (cells from ruling
lines). Per-document `decisions/{pid}.json` for calls the page does not settle (status proposed/reviewed).
Review items for what code cannot decide (unmapped glyphs, numbering scopes).

Layout rules that held across 45 protocols because they read evidence, not appearance:
- a dot-leader line is a TOC entry wherever printed; a numbered heading without dot leader ends the TOC;
- the page number is the number in a running header/footer rising by one per page;
- a number that neither continues nor exceeds the current numbering starts a scope;
- running header/footer = top/bottom-zone lines repeating on ≥40% of pages; page 1 without it = registry cover;
- table bands = one non-empty cell, others empty; framed text = one row, one single-line cell; groups inside a cell
  from bold sub-labels;
- letter-spaced pages re-extracted with a wider tolerance; inline sub/superscripts concatenated;
- rotated text: rotate coordinates before word building.

## 6. Checks — shipped with every transcript
C1 every content line in exactly one block · C2 every page covered · C3 numbered labels in order, unique ·
C4 SoA box against the soa-tables table · C5 printed headings vs TOC vs bookmarks · C6 identical rebuild ·
C7 verbatim against an independent text layer (pypdf; informative) ·
T1 every character in exactly one cell · T2 grid consistent, rows cover columns · T3 cell text on its page ·
T4 same columns on continuation pages.
The check report is part of the deliverable. In 45 protocols every failure was caught by a check.

## 7. Code vs AI
- Code wherever the page carries the evidence (ruling, numbering, dot leaders, page numbers).
- AI proposes, for a closed set, where evidence is visual only (glyph shapes, unruled tables, odd heading styles).
  Output stored as a reviewed artifact (a decisions/font-map entry), then applied by code → C6 still holds.
- Where the text layer is broken, verification = agreement with an independent extraction (OCR), measured
  against intact pages of the same file (NCT04323098: 98.3% vs baseline 99.4%, no decoding errors).
- Every node records its producer (code / model + version) via PROV.

## 8. State and known gaps (test corpus, 45 protocols)
- Clean today: 19/45 (C1 pass, ≥20 numbered headings, ≥90% heading/TOC agreement). Tables on those 19:
  94.5% of 272 pass T1–T4.
- Gaps: unnumbered or non-bold headings; text-layer defects (rotated pages, "(cid:)" encodings — one decoded,
  five unchecked); tables without row rules (self-consistent grid, checks cannot see it); rows split across a
  page break; SoA link needs table pages, not ruled boxes (19 protocols link nothing).

## 9. Open decisions
- D15 namespace for own terms (proposal in section 0).
- FRBR register: registry manifestation vs sponsor manifestation of the same expression.
- Home of the table classes (D10).
- Public structure graph: section titles are protocol text — confirm "public-able".
- Where published structure graphs live (section 2).

## 10. First steps in the repo
1. Port extract/mint/rdf/tables/checks as they are (no USDM producer); rule files with a load check; Mac paths.
2. Run on the 19 clean protocols; publish check reports.
3. Font-map decisions (NCT04323098), then the five other "(cid:)" protocols.
4. Generalise heading recognition for the remaining protocols.
