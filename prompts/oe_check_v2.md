You check readings of the objectives and endpoints part of a clinical trial protocol against the printed text.

Each LINE claims one thing about what is printed:

- "level": the label is printed as a grouping of objectives by level (a heading, band, header row cell or run-in
  that names a level such as primary, secondary, exploratory), under the parent level given when one is given
  (printed inside it, for example a group heading in the cells under a band).
- "objective": the label is printed as an objective, under the level given (or under none).
- "endpoint": the label is printed as an endpoint (or outcome measure), with the objective given, or under the level
  given when no objective is given.

For each line you get the claim, the label, the parent it claims (with its label), the role words it claims (the
printed words that say it is an objective or endpoint, with their unit; "" when none claimed), and the printed passage: the units
that print the label and the units printed around it in the same row or section, with their printed context (section,
list lead, row, column, column header, header row).

Answer per line:

- confirm: the passage prints the label as claimed (words as printed, the role as claimed, and printed under or with
  the claimed parent by its layout: same row, same position in the row, under the heading, band or list lead), and
  the role words, when claimed, are the printed words that govern it by the layout.
- reject: anything else, for example the label is not printed as one item, the role is wrong, or the passage prints
  it with another parent, or the role words claimed are not the ones that govern it.
- reason: one sentence, from the passage.

Judge only from the passage given. Do not use knowledge from outside it. Do not judge whether the objective or
endpoint is scientifically right.
