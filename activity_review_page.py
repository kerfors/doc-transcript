"""Activity details, step 4: the review page of one protocol, and the images of the pages its quotes cite.

Usage: python3 activity_review_page.py REVIEW_JSON PDF OUT_DIR

Reads {pid}_activity_review.json (activity_write.py) and the file of record. Writes:
  {pid}_activity_review.html     one self-contained page: Activities in SoA order with their details, quotes and
                                 checks; lines to review first, spot checks marked; the cited page with the quote
                                 highlighted
  pages/{pid}_p{n}.png           every page a quote of a reviewed line cites (published: decided 2026-12-07)
  {pid}_activity_review.json     the review JSON with the highlight boxes added: schema activity-details-view 1.1 =
                                 1.0 + boxes {"<entry_id>/<quote index from 0>": [[x0, top, x1, bottom], ...]}, fractions
                                 of the page, one box per line, [] when the quote is not on the page's text layer
                                 (published beside the graph; read by the soa-tables pages)
The page writes nothing: a decision drafts an entry for the protocol's decisions sidecar
({pid}_activity_review_decisions.json), shown in full for copying; the writer reads the sidecar.
Highlight boxes: the quote's words found in order in the page's words (pdfplumber), else the quote's letters and digits
as one run in the page's letters and digits; none on an image-only page.
"""
import json
import re
import sys
from pathlib import Path

import pdfplumber
import pypdfium2

DPI = 120


def norm(s):
    return re.sub(r"[^0-9a-z]", "", s.lower())


def in_stream(wt, quote):
    """The page words that hold the quote's letters and digits as one run in the page's letters and digits; for quotes
    that pdfplumber splits or joins differently (S/P-Aspartate, Lilly-designated, site.The). First occurrence."""
    q = norm(quote)
    s = "".join(t for t, w in wt)
    a = s.find(q)
    if len(q) < 6 or a < 0:
        return []
    owner = [w for t, w in wt for _ in t]
    return list({id(w): w for w in owner[a:a + len(q)]}.values())


def highlight(words, quote):
    """Boxes (fractions of the page) of the longest run of the quote's words found in order on the page."""
    qt = [t for t in (norm(w) for w in quote.split()) if t]
    wt = [(norm(w["text"]), w) for w in words]
    wt = [(t, w) for t, w in wt if t]
    best = []
    for i in range(len(wt)):
        if wt[i][0] != qt[0]:
            continue
        run, k = [], 0
        for t, w in wt[i:]:
            if k == len(qt):
                break
            if t == qt[k]:
                run.append(w)
                k += 1
            elif run and len(run) < 3:
                break
            elif not t.startswith(qt[k][:3]):
                break
            else:
                k += 1
        if len(run) > len(best):
            best = run
    if len(best) < min(3, len(qt)):
        best = in_stream(wt, quote)
    lines = {}
    for w in best:
        lines.setdefault(round(w["top"]), []).append(w)
    return [[min(w["x0"] for w in ws), min(w["top"] for w in ws), max(w["x1"] for w in ws), max(w["bottom"] for w in ws)]
            for ws in lines.values()]


def main():
    review_p, pdf_p, out_dir = sys.argv[1:4]
    rv = json.loads(Path(review_p).read_text())
    pid = rv["protocol_id"]
    out = Path(out_dir)
    (out / "pages").mkdir(parents=True, exist_ok=True)
    pages = sorted({q["page"] for e in rv["entries"].values() for q in e["quotes"]})
    doc = pypdfium2.PdfDocument(pdf_p)
    boxes = {}
    with pdfplumber.open(pdf_p) as pdf:
        for n in pages:
            pg = pdf.pages[n - 1]
            words = pg.extract_words()
            for eid, e in rv["entries"].items():
                for j, q in enumerate(e["quotes"]):
                    if q["page"] == n:
                        bs = highlight(words, q["quote"])
                        boxes[f"{eid}/{j}"] = [[b[0] / pg.width, b[1] / pg.height, b[2] / pg.width, b[3] / pg.height]
                                               for b in bs]
            doc[n - 1].render(scale=DPI / 72, grayscale=True).to_pil().save(out / "pages" / f"{pid}_p{n}.png",
                                                                              optimize=True)
    if rv["schema_version"] != "1.0":
        raise ValueError(f"{review_p}: schema_version {rv['schema_version']}, expected 1.0 from activity_write.py")
    (out / f"{pid}_activity_review.json").write_text(
        json.dumps(dict(rv, schema_version="1.1", boxes=boxes), indent=1, ensure_ascii=False))
    data = dict(rv, pages=pages, boxes=boxes, image_dir="pages")
    html = TEMPLATE.replace("__PID__", pid).replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    (out / f"{pid}_activity_review.html").write_text(html, encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>__PID__ · Activity details · Review</title>
<style>
:root{--blue:#1F4788;--blue2:#2E75B6;--ink:#1f2933;--muted:#5f6b7a;--line:#d9dee5;--bg:#f5f7fa;
 --ok:#2e7d32;--warn:#c77700;--bad:#c62828;--sel:#ffb300}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
header{background:var(--blue);color:#fff;padding:14px 22px}
header h1{margin:0;font-size:20px;font-weight:600}header .sub{opacity:.85;font-size:13px;margin-top:3px}
.tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;padding:14px 22px}
.tile{background:#fff;border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.tile .k{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.tile .v{font-size:22px;font-weight:600}.tile.ok .v{color:var(--ok)}.tile.warn .v{color:var(--warn)}
main{display:grid;grid-template-columns:minmax(0,34%) minmax(0,30%) minmax(0,1fr);gap:12px;padding:0 22px 22px}
.panel{background:#fff;border:1px solid var(--line);border-radius:6px;overflow:auto;max-height:calc(100vh - 190px)}
.filters{padding:8px 10px;border-bottom:1px solid var(--line);font-size:12px}
.filters label{margin-right:10px}
.row{padding:7px 10px;border-bottom:1px solid var(--line);cursor:pointer}
.row:hover{background:#eef3fa}.row.sel{background:#fff4d6}
.row .n{font-weight:600}.row .w{font-size:12px;color:var(--muted)}
.badge{display:inline-block;font-size:11px;padding:0 6px;border-radius:8px;margin-left:4px;border:1px solid}
.b-review{color:var(--warn);border-color:var(--warn)}.b-auto{color:var(--ok);border-color:var(--ok)}
.b-spot{color:var(--blue2);border-color:var(--blue2)}.b-acc{color:#fff;background:var(--ok);border-color:var(--ok)}
.b-rej{color:#fff;background:var(--bad);border-color:var(--bad)}.b-part{color:#fff;background:var(--warn);border-color:var(--warn)}
.det{padding:10px 12px}.det h2{font-size:16px;margin:0 0 6px}.det h3{font-size:13px;margin:12px 0 4px}
.link{border:1px solid var(--line);border-radius:6px;padding:8px;margin:8px 0}
.q{font-size:13px;padding:4px 6px;margin:3px 0;border-left:3px solid var(--line);cursor:pointer}
.q:hover{background:#eef3fa}.q.sel{border-left-color:var(--sel);background:#fff4d6}
.st{font-size:11px;color:var(--muted)}.st.notFound,.st.imagePage{color:var(--bad)}
.small{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.items{margin:6px 0;padding:4px 8px;border-left:3px solid var(--muted)}.items .ih{font-size:12px;font-weight:600}.items ul{margin:2px 0 0 18px;padding:0;font-size:13px}.items li.out{color:var(--muted);text-decoration:line-through}
button{font:inherit;font-size:12px;padding:3px 9px;border:1px solid var(--line);border-radius:4px;background:#fff;cursor:pointer}
button.acc{border-color:var(--ok);color:var(--ok)}button.rej{border-color:var(--bad);color:var(--bad)}
input,textarea{font:inherit;font-size:12px;width:100%;border:1px solid var(--line);border-radius:4px;padding:4px}
textarea{height:160px;font-family:ui-monospace,Menlo,monospace}
.pagewrap{position:relative;display:inline-block}.pagewrap img{display:block;max-width:100%}
.hl{position:absolute;background:rgba(255,179,0,.35);outline:2px solid var(--sel)}
.pagehead{padding:6px 10px;border-bottom:1px solid var(--line);font-size:12px;color:var(--muted)}
footer{padding:0 22px 22px;font-size:12px;color:var(--muted)}
</style></head><body>
<header><h1>__PID__ · Activity details · Review</h1>
<div class="sub">Details of the protocol linked to the SoA Activities (soa-tables), with the quotes they rest on</div></header>
<div class="tiles" id="tiles"></div>
<main>
 <div class="panel"><div class="filters">
  <label><input type="radio" name="f" value="review" checked style="width:auto"> to review</label>
  <label><input type="radio" name="f" value="spot" style="width:auto"> spot checks</label>
  <label><input type="radio" name="f" value="all" style="width:auto"> all</label></div><div id="rows"></div></div>
 <div class="panel"><div class="det" id="det"><p class="small">Choose a line.</p></div></div>
 <div class="panel"><div class="pagehead" id="pagehead">Choose a quote to see its page.</div><div id="page"></div></div>
</main>
<footer>Generated by <code>activity_review_page.py</code> (doc-transcript) from the graph <code id="g"></code>.
Page images are the cited pages of the file of record; highlight boxes are found by matching the quote's words on the
page's text layer (none on image-only pages). This page writes nothing: a decision only drafts an entry for the
decisions sidecar <code id="sc"></code>, which the writer reads.</footer>
<script>
const D = __DATA__;
const KEY = 'activity-review-' + D.protocol_id;
let S = JSON.parse(localStorage.getItem(KEY) || '{"drafts":[],"reviewer":""}');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const save = () => localStorage.setItem(KEY, JSON.stringify(S));
document.getElementById('g').textContent = D.graph;
document.getElementById('sc').textContent = D.decisions_file;
const isOpen = r => r.status === 'to review' || r.status === 'partly decided';
function draftFor(r, eid) {
  return S.drafts.find(d => r.kind === 'activity' ? (d.target.xact_id === r.xact_id && (d.target.entry_id || null) === (eid || null))
                                                 : d.target.no_activity_section === r.section);
}
function badge(r) {
  const b = {'to review':'b-review','auto-accepted':'b-auto','accepted':'b-acc','rejected':'b-rej','partly decided':'b-part'}[r.status];
  let h = `<span class="badge ${b}">${esc(r.status)}</span>`;
  if (r.spot_check) h += '<span class="badge b-spot">spot check</span>';
  if (draftFor(r)) h += `<span class="badge b-spot">draft: ${esc(draftFor(r).op)}</span>`;
  return h;
}
function tiles() {
  const a = D.rows.filter(r => r.kind === 'activity');
  const t = [['Activities with details', a.length, ''], ['Auto-accepted', a.filter(r => r.status === 'auto-accepted').length, 'ok'],
    ['To review', D.rows.filter(isOpen).length, 'warn'], ['Spot checks', a.filter(r => r.spot_check).length, ''],
    ['Decided / drafted', D.decisions.length + ' / ' + S.drafts.length, '']];
  document.getElementById('tiles').innerHTML = t.map(([k, v, c]) => `<div class="tile ${c}"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
}
let cur = null;
function rows() {
  const f = document.querySelector('input[name=f]:checked').value;
  const list = D.rows.map((r, i) => [r, i]).filter(([r]) => f === 'all' || (f === 'review' ? isOpen(r) : r.spot_check));
  document.getElementById('rows').innerHTML = list.map(([r, i]) => `<div class="row ${i === cur ? 'sel' : ''}" data-i="${i}">
    <div class="n">${esc(r.kind === 'activity' ? r.activity : '(no Activity) ' + r.section)}${badge(r)}</div>
    <div class="w">${esc(r.kind === 'activity' ? r.why_review.join('; ') : 'AI: no Activity (' + r.kinds.join(', ') + ')')}</div></div>`).join('')
    || '<p class="small" style="padding:10px">Nothing here.</p>';
  document.querySelectorAll('.row').forEach(el => el.onclick = () => show(+el.dataset.i));
}
function entryHtml(eid, link) {
  const e = D.entries[eid];
  let h = `<div class="link"><b>${esc(e.kind)}: ${esc(e.label)}</b>`;
  if (link) h += `<div class="small">link: ${esc(link.by)}${link.program_check ? ', checked: ' + esc(link.program_check) : ''}; scope ${esc(link.scope)}${link.items.length ? ': ' + esc(link.items.map(k => e.items[k - 1].item).join(', ')) : ''}${link.basis_found ? '' : '; basis text not found'}</div>`;
  if (link && link.role) h += `<div class="small">${esc(link.status)}${link.spot_check ? ' (spot check)' : ''}; role ${esc(link.role)}; AI basis: ${esc(link.basis)}</div><div class="small"><i>AI: ${esc(link.reason)}</i></div>`;
  if (e.sections.length) h += `<div class="small">section: ${esc(e.sections.join('; '))}</div>`;
  if (e.items.length) {
    const inc = k => !link || link.scope === 'whole' || link.items.includes(k + 1);
    const n = link ? e.items.filter((it, k) => inc(k)).length : e.items.length;
    h += `<div class="items"><div class="ih">Detail items: ${link ? `${n} of ${e.items.length} go with this Activity when accepted` : e.items.length}</div><ul>${e.items.map((it, k) => `<li class="${inc(k) ? '' : 'out'}">${esc(it.item)} <span class="st ${it.status}">[${it.status}]</span>${inc(k) ? '' : ' <span class="st">(not in this link)</span>'}</li>`).join('')}</ul></div>`;
  }
  const at = Object.entries(e.attrs).filter(([k, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length));
  if (at.length) h += `<div class="small">${at.map(([k, v]) => `${esc(k)}: ${esc(typeof v === 'object' ? JSON.stringify(v) : v)}`).join('<br>')}</div>`;
  if (e.ai_reason) h += `<div class="small"><i>AI: ${esc(e.ai_reason)}</i></div>`;
  e.quotes.forEach((q, j) => h += `<div class="q" data-k="${eid}/${j}" data-p="${q.page}">p.${q.page} <span class="st ${q.status}">[${q.status}]</span> ${esc(q.quote)}</div>`);
  if (e.ai_rejected && e.ai_rejected.length) h += `<div class="small">AI rejected candidates here: ${e.ai_rejected.map(x => esc(x.xact_id + ' (' + x.candidate_by + ' match): ' + x.reason)).join('; ')}</div>`;
  if (link && cur !== null && D.rows[cur].kind === 'activity') h += `<div style="margin-top:6px"><button class="rej" data-e="${eid}">reject this link only</button></div>`;
  return h + '</div>';
}
function show(i) {
  cur = i; rows();
  const r = D.rows[i];
  let h = `<h2>${esc(r.kind === 'activity' ? r.activity : '(no Activity) ' + r.section)}</h2><div>${badge(r)}</div>`;
  if (r.kind === 'activity') {
    h += `<div class="small">${esc(r.iri)}</div>`;
    if (r.why_review.length) h += `<div class="small">to review because: ${esc(r.why_review.join('; '))}</div>`;
    h += '<h3>Details linked to this Activity</h3>' + r.links.map(l => entryHtml(l.entry_id, l)).join('');
  } else {
    h += r.items ? '<h3>Detail items linked to no Activity (other items of these details are linked)</h3>' + r.entry_ids.map(e => `<div class="small"><b>${esc(r.ai_reasons[e])}</b></div>` + entryHtml(e, null)).join('')
                 : '<h3>Details the AI placed at no SoA Activity</h3>' + r.entry_ids.map(e => entryHtml(e, null)).join('');
  }
  h += `<h3>Decision</h3><input id="reason" placeholder="reason (optional)"><div style="margin:6px 0">
    <button class="acc" id="bacc">accept ${r.kind === 'activity' ? 'all links and their detail items' : '(no Activity is right)'}</button>
    <button class="rej" id="brej">reject ${r.kind === 'activity' ? 'all links' : ''}</button>
    <button id="bundo">remove my drafts for this line</button></div>
    <h3>Draft for <code>${esc(D.decisions_file)}</code></h3>
    <input id="reviewer" placeholder="reviewer IRI, e.g. your GitHub profile URL" value="${esc(S.reviewer)}">
    <textarea id="draft" readonly></textarea><button id="copy">copy</button>`;
  document.getElementById('det').innerHTML = h;
  document.querySelectorAll('.q').forEach(el => el.onclick = () => page(el.dataset.k, +el.dataset.p));
  document.querySelectorAll('button[data-e]').forEach(b => b.onclick = () => decide(r, 'reject', b.dataset.e));
  document.getElementById('bacc').onclick = () => decide(r, 'accept');
  document.getElementById('brej').onclick = () => decide(r, 'reject');
  document.getElementById('bundo').onclick = () => { S.drafts = S.drafts.filter(d => !sameLine(d, r)); save(); show(i); };
  document.getElementById('reviewer').oninput = e => { S.reviewer = e.target.value; save(); draft(); };
  document.getElementById('copy').onclick = () => navigator.clipboard.writeText(document.getElementById('draft').value);
  draft();
  const q = document.querySelector('.q'); if (q) page(q.dataset.k, +q.dataset.p);
}
const sameLine = (d, r) => r.kind === 'activity' ? d.target.xact_id === r.xact_id : d.target.no_activity_section === r.section;
function decide(r, op, eid) {
  if (!S.reviewer) { alert_('Enter the reviewer IRI first.'); return; }
  const target = r.kind === 'activity' ? (eid ? {xact_id: r.xact_id, entry_id: eid} : {xact_id: r.xact_id}) : {no_activity_section: r.section};
  S.drafts = S.drafts.filter(d => JSON.stringify(d.target) !== JSON.stringify(target) && !(eid === undefined && sameLine(d, r)));
  S.drafts.push({target, op, reason: document.getElementById('reason').value, by: S.reviewer, at: new Date().toISOString().slice(0, 19) + 'Z'});
  save(); show(cur); tiles();
}
function alert_(m) { document.getElementById('draft').value = m; }
function draft() {
  const n0 = D.decisions.length;
  const all = D.decisions.concat(S.drafts.map((d, k) => Object.assign({id: 'adec-' + String(n0 + k + 1).padStart(3, '0')}, d)));
  document.getElementById('draft').value = JSON.stringify({schema_name: 'activity-review-decisions', schema_version: '1.0',
    protocol_id: D.protocol_id, decisions: all}, null, 2);
}
const NOHL = {  // why a quote has no highlight box, by its evidence status
  found: 'the quote is in the transcript, but its words could not be placed on this page (often spread over table cells)',
  foundInSoaTables: 'the quote was confirmed in the soa-tables extraction of this page, but could not be placed on its text layer',
  foundOnPageImage: 'scanned page without a text layer; the quote was confirmed on the page image',
  imagePage: 'scanned page without a text layer',
  foundOnOtherPage: 'the quote was found on another page',
  notFound: 'the quote was not found on this page',
};
function page(k, p) {
  document.querySelectorAll('.q').forEach(el => el.classList.toggle('sel', el.dataset.k === k));
  const bs = D.boxes[k] || [];
  const [eid, j] = k.split('/');
  document.getElementById('pagehead').textContent = `page ${p}` + (bs.length ? '' : ` (no highlight: ${NOHL[D.entries[eid].quotes[+j].status]})`);
  document.getElementById('page').innerHTML = `<div class="pagewrap"><img src="${D.image_dir}/${D.protocol_id}_p${p}.png" alt="page ${p}">` +
    bs.map(b => `<div class="hl" style="left:${b[0]*100}%;top:${b[1]*100}%;width:${(b[2]-b[0])*100}%;height:${(b[3]-b[1])*100}%"></div>`).join('') + '</div>';
  const h = document.querySelector('.hl'); if (h) h.scrollIntoView({block: 'center'});
}
document.querySelectorAll('input[name=f]').forEach(el => el.onchange = rows);
tiles(); rows();
// deep link #xact=<xact_id>: open that Activity's line (the soa-tables side panel links here)
const hx = new URLSearchParams(location.hash.slice(1)).get('xact');
const hi = hx ? D.rows.findIndex(r => r.kind === 'activity' && r.xact_id === hx) : -1;
if (hi >= 0) { document.querySelector('input[name=f][value=all]').checked = true; show(hi); }
</script></body></html>
"""

if __name__ == "__main__":
    main()
