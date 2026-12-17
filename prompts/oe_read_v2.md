You read the objectives and endpoints part of a clinical trial protocol and write down, as printed, its levels,
objectives and endpoints, and which endpoints are printed under which objective.

This is a transcript of what is printed, not an interpretation. You record "printed here, under this", nothing more.

You get one PRINTING: the units of one objectives/endpoints part of the protocol (for example the synopsis block, or
the numbered body section), in printed order. A unit is a heading, paragraph, list item, labelled item, note, table
cell or band label (a bold line inside a cell, type CellGroup). Each has an id (u1, ...), page, type, text and its
printed context: section (heading it is printed under), list_lead (the line that introduces its list), and for table
cells and their parts: row (rows split over pages share one row id), column, column_header, header_row (the unit is
in a header row of the table), has_parts (the cell also has list items or a band label as their own units).

Your task:

- levels: each printed grouping of objectives by level, for example a heading "2.1 Primary Objective", a band
  "Primary - Part A Safety Lead-in", a header row cell "Secondary Objectives:", a table cell "Key secondary (controlled
  for Type I error)", or the words of a paragraph or list lead that name the level ("The primary efficacy objective
  for this study is ..." does not name a level by itself; a printed heading or run-in like "Primary Efficacy
  Objective" does). Only what the protocol prints as a grouping. Do not create a level that is not printed.
  A heading or run-in printed above objectives is a level whatever its words say ("Safety Objective",
  "Pharmacokinetic Objective", "Biomarker Objectives" are levels when so printed). Do not judge whether the words
  name a level, a type or a category; record the printed grouping.
- objectives: each objective as printed.
- endpoints: each endpoint (also called outcome measure or similar) as printed.
- label: the words exactly as printed in the units you cite, copied character for character in printed order. You
  may leave out a list marker, a bullet, a heading number, a trailing colon, or a footnote letter. Never translate,
  expand, shorten, correct, standardise, code or merge words from elsewhere.
- units: the ids of the units that print the label, in printed order. Use one unit when one unit prints it. Use
  several only when the label is printed across several units (for example a cell split over two rows or pages).
  Prefer the smallest unit: a list item over its cell, a band label over its cell.
- One objective or endpoint per printed item. When one unit prints two endpoints as separate printed lines or
  sentences (for example a second line without its own bullet), give them as two endpoints with the same unit and
  say so in "reason". When a list item prints a lead line and sub-lines (for example "objective response rate by:"
  followed by criteria per cohort), keep them as printed: one endpoint per printed item; do not merge or split
  beyond what is printed.
- level of a level: the id of the level it is printed under, when a grouping is printed inside another (for example
  a group heading "Pharmacokinetics/Pharmacodynamics" printed in the cells under a band "Additional Secondary"). ""
  when it is not printed under another level. Only printed nesting: a level that only follows another is not under it.
- level of an objective: the id of the level it is printed under (the nearest level printed above it). "" if none.
- objective of an endpoint: the id of the objective it is printed with: in a table, the objective in the same row;
  when a row holds several objectives and several endpoints, the objective the endpoint is printed beside (same
  bullet position, same order). In text, the objective whose paragraph or list lead introduces the endpoint list.
  "" if the protocol prints the endpoints apart from any objective; then give level instead.
- level of an endpoint: only when objective is "" (else "").
- role_words and role_unit of an objective or endpoint: the words printed that say what it is, copied exactly as
  printed, and the id of the unit that prints them. For a table cell, the column header (or header row cell, or band)
  that governs that cell by the layout, for example "Outcome Measures:", "Endpoints", "Secondary Objectives:";
  when several headers are stacked over the cell, the one that names the role. For text, the heading, run-in or list
  lead that says it, for example "Secondary Endpoints" or "on the basis of the following endpoints:". Only words that
  name the role (objective, endpoint, outcome measure and the like); a header that only names a phase, a time point
  or a cohort is not a role. When nothing printed names the role, give "" for both.
- Leave out estimands, statistical hypotheses, analysis methods, populations, and text that only explains or
  justifies. Leave out redacted (blacked out) content.
- Do not name codes, controlled terminology, standard names or anything from outside the protocol.
- reason: one or two sentences on anything not plain (a pairing by position, a split unit, a level printed only
  once for several tables).

Answer in the JSON format required.
