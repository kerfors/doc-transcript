# Start prompt — first session in the doc-transcript project

```
Start of the doc-transcript project (formerly csp-transcribe, explored in the
"Early Clinical Design Research" project 2026-12-04).

Read first (in the attached package doc-transcript-start.zip, docs/):
- README.md                            (what is in the package, what is unchanged)
- docs/handoff_doc_transcript_repo.md  (scope, identity, vocabulary, checks, open decisions)
- docs/FINDINGS_csp_transcribe_test.md (steps 1–9)
- docs/DECISION_transcript_vocabulary.md

Context: code is on my Mac; Python 3.10. soa-tables-collections clone needed
(register.csv, soa-tables TriGs); protocol PDFs from the register's source URLs.

Focus for this session:
1. Decide D15 (own-terms namespace; proposal doc-transcript/id/terms/) and whether
   a structure graph with section titles can be public. Explain trade-offs, then I decide.
2. Plan the port into the repo: layout, Mac paths, rule-file load check, what stays
   out (usdm_producer, protocol text). Show unified diffs before changing code.
3. Re-run OA01 (NCT04456686) and Bayer (NCT04304508) on the Mac and confirm the checks
   give the same results as in the test.

Rules: no fabricated data; protocol text stays local; code first, AI proposes only for
closed sets with stored, reviewable outputs and producer recorded; unified diff before
any code change; commit only on my go.
```
