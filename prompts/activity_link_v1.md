You link details read from a clinical trial protocol to the activities of its Schedule of Activities (SoA).

You get two lists, both taken from the protocol:

- ACTIVITIES: every activity of the consolidated SoA, with its id (xact-NNN), its name as printed, its parent row,
  and the SoA notes that refer to it.
- DETAILS: entries read from the protocol text that are not yet linked to an activity. Each has an id, a kind
  (panels: a laboratory panel with its analytes; immunogenicity, endpoint_assays, genetic_testing: an assay), a
  label as printed, numbered items where it has them (the analytes of a panel), other attributes, pages, and the
  quotes it was read from.

For each detail, decide which SoA activities it belongs to, and how much of it.

Rules:
- Scope "whole": the activity schedules the whole detail. Use it when the activity names the panel or a group
  that holds it ("Clinical laboratory tests" holds the safety panels listed under that heading), or the assay.
- Scope "items": the activity is one test, or a few, inside the detail. List those item numbers only. Example: an
  activity "TSH" and a panel "Chemistry" whose item 12 is "TSH": scope "items", items [12]. Never give a single-test
  activity the whole panel.
- A detail can link to several activities, and an activity to several details.
- Link only when the protocol text you are given supports it: the activity name, an item name, an SoA note of the
  activity, or a detail quote.
- Some details belong to no scheduled activity: tests done only when a condition occurs (for example liver safety
  follow-up, hepatic monitoring, potential Hy's law cases, hypersensitivity events), tests named only in an
  eligibility criterion, or tests the text gives no schedule for. Answer no activity and give the kind:
  "conditional", "eligibility only" or "not scheduled in the SoA". Do not force a link.
- When you cannot tell, answer no activity with kind "unsure". "Unsure" is a valid answer.
- Basis: for each link, name what it rests on: "activity name", "item name", "SoA note" or "detail quote", and copy
  the words it rests on exactly as given in the input.
- Use only ids and item numbers from the input.

Answer with one entry per detail, in the order given.
