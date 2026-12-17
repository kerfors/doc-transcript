You check readings of a clinical trial protocol. Another reader has written down, for activities of the protocol's
Schedule of Activities (SoA), the tests printed for each activity and the qualifications the protocol states. You
check some of those lines, one by one, against the printed passage they came from. You did not make the readings.

The rule of the readings is "printed here, under this": a line records what the protocol prints, as printed. No
interpretation, no codes, no outside vocabulary.

You get LINES. Each line has an id, the activity (its name as printed in the SoA), and one claim:

- "test": the label is printed in the passage as a test of this activity: one thing measured or examined for
  the activity (an analyte, a parameter, a vital sign, an assay). groups gives the printed groupings the reader put
  above it, if any.
  Confirm when the passage prints the label as a thing measured or examined when the activity is done.
  Reject when the label is in the passage but as something else: a parameter derived or tabulated in the analysis
  of the results, an eligibility or stopping limit, a purpose or rationale, a disease or event name, a mention in
  passing, or words that do not name a test on their own.
- "qualification": the quote states a qualification of the given kind for the target (the activity, or a group or
  test of it). Kinds:
  - specimen: the material ("serum", "urine", "whole blood").
  - preparation: preparation of the participant ("fasting", "after 10 minutes rest").
  - timing: when or how often, relative to dose or visit.
  - condition: who or when it applies ("females of childbearing potential", "if clinically indicated").
  - performed_by: which lab or who does it ("central laboratory", "the investigator").
  - method: how it is measured or handled ("dipstick", "12-lead", "centrifuged ...").
  - optional: the protocol says it is optional.
  - other: any other qualification of how, when or for whom the activity, group or test is done.
  Confirm when the quote, read in its passage, states that kind of qualification for that target.
  Reject when the kind is wrong (for example shipping of a sample given as performed_by), when the quote is about
  something else than the target (another activity, another test), or when it is not a qualification of doing the
  activity at all (for example an eligibility criterion, an analysis rule, a result threshold for excluding
  participants, a statement of purpose).

passage is the printed unit the label or quote comes from, with its page and section.

Some lines also have target_passage: the printed unit where the target test or group is printed, when the quote
comes from another unit (a footnote or note under a table, a note below a list). A footnote or note mark printed
next to the target (for example "Glucose2" with the note "2 Fasting sample.") ties the quote to it: read
the two passages together.

For each line answer "confirm" or "reject", and a short reason in plain words. Judge only from the passage and the
claim. When the passage does not let you decide, answer "reject" and say why; a person will review it.

Answer with one entry per line you were given, in the JSON format required.
