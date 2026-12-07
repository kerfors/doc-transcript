"""CDISC links, review page of one protocol: the lab and VS / ECG links to CDISC terms, links to review first.

Usage: python3 cdisc_links_review_page.py OUT_HTML DECISIONS_JSON VIEW_JSON [VIEW_JSON ...]

VIEW_JSON       {pid}_lab_cdisc_links.json and / or {pid}_vs_eg_cdisc_links.json (cdisc_links_view.py) of one protocol
DECISIONS_JSON  the protocol's sidecar {pid}_cdisc_links_review_decisions.json, or - when there is none yet
The page writes nothing: a decision drafts an entry for the sidecar (schema cdisc-links-review-decisions 1.0), shown in
full for copying. An entry names the link by graph kind (lab, vs_eg), target IRI and NCIt code (link IRIs are
positional), with op accept, reject or change (another test code from the link's alternatives, and / or another
Dataset Specialization from its options).
"""
import json
import sys
from pathlib import Path


def main():
    out_html, dec_p, views = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    docs = [json.loads(Path(v).read_text()) for v in views]
    pids = {d["protocol_id"] for d in docs}
    if len(pids) != 1:
        raise SystemExit(f"view JSONs of more than one protocol: {sorted(pids)}")
    pid = pids.pop()
    for d in docs:
        if d["schema"] != "cdisc-links-view 1.0":
            raise SystemExit(f"{d['graph']}: schema {d['schema']}, expected cdisc-links-view 1.0")
    dec = json.loads(Path(dec_p).read_text()) if dec_p != "-" else {"decisions": []}
    links = []
    for d in docs:
        kind = "lab" if d["graph"].endswith("/lab-cdisc-links-v1") else "vs_eg"
        for l in d["links"]:
            links.append(dict(l, graph_kind=kind))
    data = {"protocol_id": pid, "decisions_file": f"{pid}_cdisc_links_review_decisions.json",
            "decisions": dec["decisions"], "links": links,
            "graphs": [{"graph": d["graph"], "rule_version": d["rule_version"], "pin": d["cdisc_for_all_pin"],
                        "producer": d["graph_producer_commit"]} for d in docs]}
    html = TEMPLATE.replace("__PID__", pid).replace("__DATA__",
                                                    json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out_html.write_text(html, encoding="utf-8")
    print(out_html, len(links), "links")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>__PID__ · CDISC links · Review</title>
<style>
:root{--blue:#1F4788;--blue2:#2E75B6;--ink:#1f2933;--muted:#5f6b7a;--line:#d9dee5;--bg:#f5f7fa;
 --ok:#2e7d32;--warn:#c77700;--bad:#c62828}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
header{background:var(--blue);color:#fff;padding:14px 22px}
header h1{margin:0;font-size:20px;font-weight:600}header .sub{opacity:.85;font-size:13px;margin-top:3px}
.tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;padding:14px 22px}
.tile{background:#fff;border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.tile .k{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.tile .v{font-size:22px;font-weight:600}.tile.ok .v{color:var(--ok)}.tile.warn .v{color:var(--warn)}
main{display:grid;grid-template-columns:minmax(0,45%) minmax(0,1fr);gap:12px;padding:0 22px 22px}
.panel{background:#fff;border:1px solid var(--line);border-radius:6px;overflow:auto;max-height:calc(100vh - 190px)}
.filters{padding:8px 10px;border-bottom:1px solid var(--line);font-size:12px}
.filters label{margin-right:8px}.filters select{font:inherit;font-size:12px}
.row{padding:6px 10px;border-bottom:1px solid var(--line);cursor:pointer}
.row:hover{background:#eef3fa}.row.sel{background:#fff4d6}
.row .n{font-weight:600}.row .w{font-size:12px;color:var(--muted)}
.badge{display:inline-block;font-size:11px;padding:0 6px;border-radius:8px;margin-left:4px;border:1px solid}
.b-toReview{color:var(--warn);border-color:var(--warn)}.b-autoAccepted{color:var(--ok);border-color:var(--ok)}
.b-dom{color:var(--blue2);border-color:var(--blue2)}.b-wrong{color:#fff;background:var(--bad);border-color:var(--bad)}
.b-doubt{color:var(--bad);border-color:var(--bad)}.b-draft{color:#fff;background:var(--blue2);border-color:var(--blue2)}
.b-ai{color:#6a1b9a;border-color:#6a1b9a}
.det{padding:10px 12px}.det h2{font-size:16px;margin:0 0 6px}.det h3{font-size:13px;margin:12px 0 4px}
table{border-collapse:collapse;font-size:13px;width:100%}td{padding:3px 6px;border-bottom:1px solid var(--line);vertical-align:top}
td.k{color:var(--muted);width:30%}
.small{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
button{font:inherit;font-size:12px;padding:3px 9px;border:1px solid var(--line);border-radius:4px;background:#fff;cursor:pointer}
button.acc{border-color:var(--ok);color:var(--ok)}button.rej{border-color:var(--bad);color:var(--bad)}
input,textarea,select.w{font:inherit;font-size:12px;width:100%;border:1px solid var(--line);border-radius:4px;padding:4px}
textarea{height:170px;font-family:ui-monospace,Menlo,monospace}
footer{padding:0 22px 22px;font-size:12px;color:var(--muted)}
</style></head><body>
<header><h1>__PID__ · CDISC links · Review</h1>
<div class="sub">Lab, vital signs and ECG items of the Activity details linked to SDTM CT test terms and COSMoS Dataset Specializations (cdisc-for-all)</div></header>
<div class="tiles" id="tiles"></div>
<main>
 <div class="panel"><div class="filters">
  <label><input type="radio" name="f" value="toReview" checked style="width:auto"> to review</label>
  <label><input type="radio" name="f" value="autoAccepted" style="width:auto"> auto-accepted</label>
  <label><input type="radio" name="f" value="all" style="width:auto"> all</label>
  <select id="dom"><option value="">all domains</option></select>
  <select id="rule"><option value="">all rules</option></select>
  <div style="margin-top:6px"><button id="bulk" class="acc">accept all shown, not yet drafted</button>
  <span class="small" id="shown"></span></div></div><div id="rows"></div></div>
 <div class="panel"><div class="det" id="det"><p class="small">Choose a link.</p></div></div>
</main>
<footer>Generated by <code>cdisc_links_review_page.py</code> (doc-transcript) from <span id="g"></span>.
This page writes nothing: a decision only drafts an entry for the decisions sidecar <code id="sc"></code>, which the
writers read. Drafts are kept in this browser (localStorage) until copied.</footer>
<script>
const D = __DATA__;
const KEY = 'cdisc-links-review-' + D.protocol_id;
let S = JSON.parse(localStorage.getItem(KEY) || '{"drafts":[],"reviewer":""}');
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const save = () => localStorage.setItem(KEY, JSON.stringify(S));
document.getElementById('g').innerHTML = D.graphs.map(g => `<code>${esc(g.graph)}</code> (${esc(g.rule_version)}, producer ${esc(g.producer.slice(0, 7))}, pin ${esc(g.pin)})`).join(', ');
document.getElementById('sc').textContent = D.decisions_file;
const tkey = l => ({graph: l.graph_kind, target: l.target, nci_code: l.test.nci_code});
const same = (a, b) => a.graph === b.graph && a.target === b.target && a.nci_code === b.nci_code;
const draftOf = l => S.drafts.find(d => same(d.link, tkey(l)));
const decOf = l => D.decisions.find(d => same(d.link, tkey(l)));
const ruleOf = l => l.match_rule.startsWith('otherDomain') ? 'otherDomain' : l.match_rule;
[...new Set(D.links.map(l => l.domain))].sort().forEach(v => document.getElementById('dom').insertAdjacentHTML('beforeend', `<option>${esc(v)}</option>`));
[...new Set(D.links.map(ruleOf))].sort().forEach(v => document.getElementById('rule').insertAdjacentHTML('beforeend', `<option>${esc(v)}</option>`));
function badges(l) {
  let h = `<span class="badge b-dom">${esc(l.domain)}</span><span class="badge b-${l.review_status}">${esc(l.review_status)}</span>`;
  if (l.proposal) h += `<span class="badge b-ai">AI ${esc(l.proposal.confidence)}</span>`;
  if (l.check && l.check.test_verdict !== 'agree') h += `<span class="badge b-${l.check.test_verdict}">check: ${esc(l.check.test_verdict)}</span>`;
  const d = draftOf(l) || decOf(l); if (d) h += `<span class="badge b-draft">${draftOf(l) ? 'draft' : 'decided'}: ${esc(d.op)}</span>`;
  return h;
}
function tiles() {
  const t = [['Links', D.links.length, ''], ['Auto-accepted', D.links.filter(l => l.review_status === 'autoAccepted').length, 'ok'],
    ['To review', D.links.filter(l => l.review_status === 'toReview').length, 'warn'],
    ['AI proposals', D.links.filter(l => l.proposal).length, ''], ['Decided / drafted', D.decisions.length + ' / ' + S.drafts.length, '']];
  document.getElementById('tiles').innerHTML = t.map(([k, v, c]) => `<div class="tile ${c}"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
}
let cur = null;
function shownList() {
  const f = document.querySelector('input[name=f]:checked').value, dm = document.getElementById('dom').value, ru = document.getElementById('rule').value;
  return D.links.map((l, i) => [l, i]).filter(([l]) => (f === 'all' || l.review_status === f) && (!dm || l.domain === dm) && (!ru || ruleOf(l) === ru));
}
function rows() {
  const list = shownList();
  document.getElementById('shown').textContent = list.length + ' shown';
  document.getElementById('rows').innerHTML = list.map(([l, i]) => `<div class="row ${i === cur ? 'sel' : ''}" data-i="${i}">
    <div class="n">${esc(l.item_text)} → ${esc(l.test.testcd)} ${esc(l.test.test_name)}${badges(l)}</div>
    <div class="w">${esc(l.detail_label)} · ${esc(l.activity_names.join('; '))}</div></div>`).join('') || '<p class="small" style="padding:10px">Nothing here.</p>';
  document.querySelectorAll('.row').forEach(el => el.onclick = () => show(+el.dataset.i));
}
function tr(k, v) { return v === null || v === undefined || v === '' ? '' : `<tr><td class="k">${k}</td><td>${v}</td></tr>`; }
function show(i) {
  cur = i; rows();
  const l = D.links[i], sp = l.specialization;
  let h = `<h2>${esc(l.item_text)}</h2><div>${badges(l)}</div><table>`;
  h += tr('detail', esc(l.detail_label)) + tr('Activities', esc(l.activity_names.join('; ')));
  h += tr('test', `<b>${esc(l.test.testcd)}</b> ${esc(l.test.test_name)} <span class="small">(${esc(l.domain)}, NCIt ${esc(l.test.nci_code)})</span>`);
  h += tr('match', `${esc(l.match_rule)} on “${esc(l.matched_text)}”`);
  h += tr('specialization', sp ? `<b>${esc(sp.id)}</b> ${esc(sp.short_name)}<br><span class="small">specimen ${esc(sp.specimen) || '-'}; method ${esc(sp.method) || '-'}; unit ${esc(sp.unit) || '-'}</span>` : '<span class="small">none chosen</span>');
  h += tr('specialization rule', esc(l.specialization_rule));
  if (l.specialization_options.length > 1) h += tr('options', l.specialization_options.map(o => `${esc(o.id)} <span class="small">${esc(o.specimen || '')} ${esc(o.method || '')}</span>`).join('<br>'));
  if (l.alternatives.length) h += tr('alternatives', l.alternatives.map(a => `${esc(a.testcd)} ${esc(a.test_name)}`).join('<br>'));
  if (l.proposal) h += tr('AI proposal', `${esc(l.proposal.confidence)}: <i>${esc(l.proposal.reason)}</i>`);
  if (l.check) h += tr('AI check', `test ${esc(l.check.test_verdict)}, specialization ${esc(l.check.specialization_verdict)}: <i>${esc(l.check.reason)}</i>`);
  h += tr('item', `<span class="small">${esc(l.target)}</span>`) + '</table>';
  const testOpts = [l.test].concat(l.alternatives).map(a => `<option value="${esc(a.nci_code)}">${esc(a.testcd)} ${esc(a.test_name)}</option>`).join('');
  const spOpts = ['<option value="">(none)</option>'].concat(l.specialization_options.map(o => `<option value="${esc(o.id)}" ${sp && sp.id === o.id ? 'selected' : ''}>${esc(o.id)} ${esc(o.short_name)}</option>`)).join('');
  h += `<h3>Decision</h3><input id="reason" placeholder="reason (optional)">
    <div style="margin:6px 0"><button class="acc" id="bacc">accept</button> <button class="rej" id="brej">reject</button>
    <button id="bundo">remove my draft</button></div>
    <div class="small">or change: test <select class="w" id="ct">${testOpts}</select> specialization <select class="w" id="cs">${spOpts}</select>
    <button id="bchg" style="margin-top:4px">accept with this change</button></div>
    <h3>Draft for <code>${esc(D.decisions_file)}</code></h3>
    <input id="reviewer" placeholder="reviewer IRI, e.g. your GitHub profile URL" value="${esc(S.reviewer)}">
    <textarea id="draft" readonly></textarea><button id="copy">copy</button>`;
  document.getElementById('det').innerHTML = h;
  document.getElementById('bacc').onclick = () => decide(l, {op: 'accept'});
  document.getElementById('brej').onclick = () => decide(l, {op: 'reject'});
  document.getElementById('bchg').onclick = () => {
    const c = {op: 'change'}, t = document.getElementById('ct').value, s = document.getElementById('cs').value;
    if (t !== l.test.nci_code) c.nci_code = t;
    if (s !== (sp ? sp.id : '')) c.specialization = s || null;
    if (Object.keys(c).length === 1) { document.getElementById('draft').value = 'Nothing changed: choose another test or specialization.'; return; }
    decide(l, c);
  };
  document.getElementById('bundo').onclick = () => { S.drafts = S.drafts.filter(d => !same(d.link, tkey(l))); save(); show(i); tiles(); };
  document.getElementById('reviewer').oninput = e => { S.reviewer = e.target.value; save(); draft(); };
  document.getElementById('copy').onclick = () => navigator.clipboard.writeText(document.getElementById('draft').value);
  draft();
}
function entry(l, c, reason) {
  return Object.assign({link: tkey(l)}, c, {reason: reason || '', by: S.reviewer, at: new Date().toISOString().slice(0, 19) + 'Z'});
}
function decide(l, c) {
  if (!S.reviewer) { document.getElementById('draft').value = 'Enter the reviewer IRI first.'; return; }
  S.drafts = S.drafts.filter(d => !same(d.link, tkey(l)));
  S.drafts.push(entry(l, c, document.getElementById('reason').value));
  save(); show(cur); tiles();
}
document.getElementById('bulk').onclick = () => {
  if (!S.reviewer) { document.getElementById('shown').textContent = 'open a link and enter the reviewer IRI first'; return; }
  shownList().forEach(([l]) => { if (!draftOf(l) && !decOf(l)) S.drafts.push(entry(l, {op: 'accept'}, 'bulk accept of shown links')); });
  save(); tiles(); rows(); if (cur !== null) show(cur);
};
function draft() {
  const n0 = D.decisions.length;
  const all = D.decisions.concat(S.drafts.map((d, k) => Object.assign({id: 'cdec-' + String(n0 + k + 1).padStart(4, '0')}, d)));
  document.getElementById('draft').value = JSON.stringify({schema_name: 'cdisc-links-review-decisions', schema_version: '1.0',
    protocol_id: D.protocol_id, decisions: all}, null, 2);
}
document.querySelectorAll('input[name=f]').forEach(el => el.onchange = rows);
document.getElementById('dom').onchange = rows; document.getElementById('rule').onchange = rows;
tiles(); rows();
</script></body></html>
"""

if __name__ == "__main__":
    main()
