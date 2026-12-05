# Decision: transcript vocabulary for csp-transcribe

Date: 2026-12-04. **Accepted by Kerstin 2026-12-04 and applied** to the csp-transcribe test on both protocols
(see `claude/test_csp_transcribe_NCT04456686.md`, step 5). D15 stays open. Sources: doc2data-rules `vocab/d2d.ttl` and
`TRANSCRIPT-VOCABULARY.md` (v0 draft, repo closed 2026-11-18); soa-tables `schemas/rdf/soa-tables-facts.shacl.ttl`
and `documents/rdf-interface.md` (B33, decided 2026-12-04); `ct:` as built in today's csp-transcribe test.

Overall proposal: **soa-tables B33 conventions** (standard terms emitted directly, one own class per node, standard
types in addition, plain SPARQL), **d2d's element set and checks** where `ct:` lacks them, **no IAO/BFO at transcript
level** (BFO alignment belongs to the design layer, which points at transcript nodes as evidence).

## Shared by all three already (no decision)

- File `{B}sha256/{hex}` of the file of record; Page `{M}/page/{n}`, physical page from 1; elements
  `{M}/{producer}/{localId}`; local ids minted by code from printed position; a new version is a new file.
- One producer per segment; producers meet at Page IRIs.

## Decisions

| # | Concern | d2d (doc2data-rules) | ct: (today) | st: (soa-tables) | Proposed | Why |
|---|---|---|---|---|---|---|
| D1 | Class basis | own classes `rdfs:subClassOf` IAO; DoCO as `skos:closeMatch` | own class + DoCO type on the instance | own class + standard type (`doco:Table`, `fabio:Page`) | **st:** one own class per node, DoCO/FaBiO types in addition | same reading as the sibling graph; B33 is the latest decision; IAO/BFO compliance is a design-layer concern |
| D2 | Containment | specific `inSection`, `inList`, `inListItem`, `inTable`, `onPage` … (sub-properties of BFO part of) + `withinSection` shortcut | `dct:isPartOf` to direct container | `dct:isPartOf` (row → table, page → file) | **`dct:isPartOf`** to the direct container **+ d2d's `withinSection`** (nearest section, stated on every element, recomputed by a check) | plain SPARQL sees `dct:isPartOf`; rules without inference need the shortcut (today's producer had to walk `isPartOf+` and filter for the lowest section) |
| D3 | Reading order | `d2d:order` (from 1, in container) | `ct:position` | `st:position`, `rowPosition`, `columnPosition` | **`position`**, from 1, in the direct container | one name across both graphs |
| D4 | Pages | `onPage` repeated for every page an element is on | `onPage` (one page) or `firstPage`/`lastPage` | same as ct: | **st:** `onPage` or `firstPage`/`lastPage`; `pageLabel` (printed page number) on the Page | consistent with soa-tables; the anchors (D8) give per-page detail |
| D5 | Printed number and heading | `d2d:number`, `d2d:heading` literals on the section | `dct:identifier`, `dct:title` on the section **and** SectionLabel/SectionTitle nodes | `dct:identifier`, `dct:title` | **`dct:identifier`, `dct:title`** on the section; **drop** the SectionLabel/SectionTitle nodes | the nodes duplicate the literals (2 extra nodes per section, 198 in Bayer) and no query used them |
| D6 | Running text | `d2d:text`, `trailingText` | `ct:text`, `ct:rawText` in the text graph | `st:text` (notes), `st:name` (activities) | **`text`** in the text graph; `rawText` only for untranscribed boxes | text stays out of the public structure graph |
| D7 | "Label: value" lines | **`d2d:LabelledItem`** with `label` + `text` | none (producer regex) | — | **adopt `LabelledItem`** (`label`, `text`); also when the value is printed under a bold label line | moves the title-page parsing from the producer into the transcript, as a printed fact |
| D8 | Lead-in of a list | **`d2d:ListLead`** (also a Sentence/Paragraph) | plain Paragraph | — | **adopt `ListLead`** as an additional class on the paragraph before a list | criteria lead-ins ("Participants are eligible … only if all of the following …") become findable |
| D9 | List items, nesting | `ListItem`, `inListItem` (sub-item inside item) | `ListItem` + `marker` + `indentLevel` (flat list) | `st:marker` (notes) | **`ListItem` + `marker`**; nesting as containment (**sub-item `dct:isPartOf` its item**, d2d style) instead of `indentLevel` | nesting is printed structure; the producer then needs no level arithmetic |
| D10 | Tables | `Row`, `Column`, `Cell`, `RowGroup` | `TableBox` + caption + notes; table content not transcribed | `SourceTable/Row/Column/Cell`, unified layer | csp: **`TableBox`, `BoxCaption`, `BoxNote` only**; table content stays with soa-tables classes (extended to other table types later) | one table machinery, one review process; d2d's own conclusion was that per-layout table scripts did not carry |
| D11 | Anchors | **Web Annotation**: `oa:SpecificResource`, FragmentSelector `page=n`, TextQuoteSelector `oa:exact` | none | none (on the "later" list, B33) | **adopt d2d anchors**, in the **text graph** (the quote is printed text) | verifiable against the page; keeps the quote out of the public graph |
| D12 | Checks | verbatim, structure, coverage, drift, register | line accounting, page coverage, label order, SoA link, rebuild, headings vs TOC vs bookmarks | round trip, closed shapes, rebuild, pages | **keep csp's**; **add d2d verbatim** (every `text` found on its page in the text layer) and **drift** (decided mapping rows still match their printed label) | line accounting proves every line is used once; verbatim proves nothing was altered |
| D13 | Document furniture | — | `CoverPage`, `FrontMatter`, `BodyMatter`, `AppendedPage`, `Redaction`, `TocEntry` | — | **keep as own classes**; DoCO types where DoCO has one (`FrontMatter`, `BodyMatter`, `TableOfContents`, `Footnote`) | needed for registry files (cover page, e-signature page) and redacted content; d2d did not meet them |
| D14 | Transcription record | run as `prov:Activity` with transcriber / checker roles, `textNormalization` | `ct:Transcription`, `refersToGraph`, `refersToCollectionsCommit` | `st:Transcription` with `collectionsCommit`, `codeCommit`, `prov:generatedAtTime` | **st:** pins, plus d2d's **`textNormalization`** | same build discipline as soa-tables; normalisation matters once verbatim checks run |
| D15 | Namespace of own terms | `urn:jt:d2d:` (to move to w3id) | `kerfors.github.io/csp-transcribe/id/terms/` (provisional) | `kerfors.github.io/soa-tables/id/terms/` | **open**, tied to the File/Page base question | decide together with where File/Page IRIs live |

## Not part of this decision

- **Register / FRBR** (study, work, expression; which file embodies which version): d2d has a generated register
  (`assignments.tsv` + pinned CT.gov records); soa-tables has `register.csv`. Separate decision, needed before the
  USDM StudyVersion / document version links rely on it.
- **Rules (`jt:`) and mapping data (SSSOM)**: the port of the USDM producer, after this decision.

## Effect if accepted

Extractor emits LabelledItem, ListLead, nested items, anchors; `rdf.py` renames terms; checks gain verbatim and drift;
producer drops its title-page regex and level arithmetic. Re-run both protocols: transcript checks pass, USDM output
identical to 2026-12-04 except the ids of criteria built from nested items.
