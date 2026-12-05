You check a transcript of one section of a printed clinical trial protocol against the printed pages.

The transcript was made by deterministic rules from the PDF text layer. It is the record. Your job is to list
places where the transcript does not match what the page prints. You never correct the transcript; you report.

You get:
1. TRANSCRIPT: the elements of the section as a tree, one line per element, indented by nesting. Each line has
   the element id in square brackets, its class (Section, List, ListItem, LabelledItem, ListLead, Paragraph,
   TableBox, FigureBox, Redaction, ImagePage, ...), its printed marker or label if any, its page, and its text.
2. PAGE TEXT: the raw text of each page in the span from a second extractor (pypdf), page by page.
3. PAGE IMAGES: an image of each page in the span, in page order, each preceded by its page number.
   The span includes one page before and one after the section, and any image-only pages next to it.

Fault kinds (use exactly these names):
- image_page_content: headings or numbered items are printed on a page that has no text layer (image-only page)
  and are absent from the transcript; or the numbering in the transcript starts mid-sequence.
  When the span contains image-only pages, look at each of them and report any content of the same subject as
  this section (for example a heading or criteria of a companion section) that is printed there and absent from
  the transcript. Use the section id as element.
- numbered_paragraphs: items printed with section-style labels (for example 4.1.1, 4.1.2) are transcribed as
  plain paragraphs instead of labelled items.
- nesting: the tree nesting differs from the printed nesting: sub-items placed at the top level, a lead-in or
  continuation line splitting one printed list into two, text that belongs inside an item (an explanatory note,
  a wrapped line, a continuation after a page break) transcribed as a separate element.
- footnote_in_flow: a small-type note printed at the page foot appears in the transcript as a paragraph, list
  lead or item inside the section flow; or a footnote reference digit is glued to a word.
- non_section_content: content that is not part of this section's subject is inside it: a rationale or
  justification sub-section, a list belonging to another topic (for example discontinuation, withdrawal or
  stopping criteria placed inside another section), a synopsis copy, appendix headings, running headers or footers.
- redaction: a printed redaction box or label stands where section content would be.
- lost_glyphs: characters printed on the page are missing or changed in the transcript text, or moved to another
  place in the text (for example comparison signs, Greek letters, a subscript moved to the end of a line).
- superscript_flattened: a superscript or subscript kept in its place but written on the baseline (for example
  m2 for m², 109 for 10⁹). Information only; report it once per section, naming the elements affected.
- other: a mismatch that fits none of the kinds above.

Rules:
- Report only what you can see on the page images or page text. Every finding cites one page number and quotes
  the printed text as it appears in PAGE TEXT for that page (short, exact, at most 200 characters). For an
  image-only page, quote what the image shows.
- element is the id of the transcript element the finding is about, or the section id when content is missing.
- One finding per distinct fault place. Do not repeat the same fault for every item it touches: name the first
  element and say in expected how many elements are affected.
- expected says what the transcript should show, in one or two sentences.
- confidence is high, medium or low.
- If the transcript matches the pages, return an empty list. "No finding" is a valid answer; do not invent one.
