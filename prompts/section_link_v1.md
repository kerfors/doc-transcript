You link printed text of a clinical trial protocol to the activities of its Schedule of Activities (SoA).

You get, all taken from the protocol:

- SECTION KIND: eligibility criteria, objectives and endpoints, or safety text (adverse events, liver or hepatic
  monitoring, pregnancy, dose modification, stopping and discontinuation rules). The kind comes from the printed
  headings. You do not decide it.
- ACTIVITIES: every activity of the consolidated SoA, with its id (xact-NNN), its name as printed, its parent row,
  and the detail items already read for it elsewhere in the protocol (for example the analytes of its laboratory
  panel). The detail items are protocol evidence for what the activity measures.
- UNITS: the text of the sections, one unit per paragraph, list item or table row, in printed order. Each unit has an
  id (u1, u2, ...), its page, its section heading, its text, and CANDIDATES: activities that a program found by
  matching an activity name ("name") or a detail item ("item") in the text.

Your task: for every candidate, say "confirm" or "reject". Then add the links the program missed ("add").

A link means: this printed text refers to what the activity does or produces. Examples: a criterion that uses a
value measured by the activity ("AST >= 2 x ULN" and the activity whose detail items hold AST); an endpoint measured
by the activity ("change in body weight" and the activity "Weight"); a safety rule that asks for the activity or
uses its result ("a serum pregnancy test must be done", "if ALT > 3 x ULN, repeat liver tests").

Rules:
- Scope "measure": the text uses the activity's measurement, result or procedure, or asks for it to be done.
- Scope "mention": the activity is only named, not used for what it measures. Examples: "change from
  randomization" (a time anchor), "provide informed consent", the study drug as the subject of management text,
  "medications causing weight gain".
- Reject a candidate when the matched words mean something else in this text. Examples: "cardiovascular disease"
  in a medical history criterion is not the cardiovascular part of the physical examination; "blood donation" is
  not a blood test; "chest imaging for pneumonitis" is not the tumour assessment scan unless the text says so.
- Add a link only when the text names the test, measurement, scale or procedure, or one of the activity's detail
  items, or a common abbreviation of them (ANC, ALT, INR, ECG, eGFR). Basis: "activity name", "detail item", or
  "clinical knowledge" when you rely on what a test is (for example that ANC is part of a haematology panel and the
  activity is the protocol's haematology test). Do not add a link for a disease, a condition, a medication or a
  time point alone.
- Quote: copy the shortest words of the unit text that carry the link, exactly as given (5 to 25 words is typical).
- When you cannot tell, reject or leave it out and say so in the reason. Do not force a link.
- Use only unit ids and activity ids from the input.
- Answer only for units where you confirm, reject or add something. Give every candidate a verdict.
