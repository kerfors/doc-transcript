"""CDISC links, pattern review across protocols: decide once for what repeats (Kerstin 2026-12-07: patterns + rule
decisions + sample).

Usage: python3 cdisc_links_pattern_page.py OUT_HTML DECISIONS_JSON VIEW_JSON [VIEW_JSON ...]

VIEW_JSON       every {pid}_{lab,vs_eg}_cdisc_links.json (cdisc_links_view.py)
DECISIONS_JSON  the sidecar cdisc_links_pattern_decisions.json, or - when there is none yet
Links to review fall in three groups:
  rule     links made by a rule that is always to review: ECG measurement mode (egmode*), blood pressure (bp_rule);
           one decision per rule
  sample   AI proposals with confidence high: a fixed sample of 10% (the rows with the lowest sha256 of the target
           IRI), each decided; then one decision for the class
  pattern  the rest, grouped by item text (lower case, trimmed), test code and Specialization; one decision per
           pattern, applied in every protocol; most frequent first
The page writes nothing: decisions are drafted for the sidecar (schema cdisc-links-pattern-decisions 1.0), shown in
full for copying.
"""
import hashlib
import json
import math
import sys
from pathlib import Path


def group(l):
    if l["match_rule"].startswith("egmode"):
        return "rule", "egmode"
    if l["match_rule"] == "bp_rule":
        return "rule", "bp_rule"
    if l["proposal"] and l["proposal"]["confidence"] == "high":
        return "sample", "ai-high"
    return "pattern", None


def main():
    out_html, dec_p, views = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    rows = []
    for v in views:
        d = json.loads(Path(v).read_text())
        if d["schema"] != "cdisc-links-view 1.0":
            raise SystemExit(f"{v}: schema {d['schema']}, expected cdisc-links-view 1.0")
        kind = "lab" if d["graph"].endswith("/lab-cdisc-links-v1") else "vs_eg"
        for l in d["links"]:
            if l["review_status"] == "toReview":
                rows.append(dict(l, protocol_id=d["protocol_id"], graph_kind=kind))
    rules, hi, pats = {}, [], {}
    for l in rows:
        g, k = group(l)
        if g == "rule":
            rules.setdefault(k, []).append(l)
        elif g == "sample":
            hi.append(l)
        else:
            sp = l["specialization"]["id"] if l["specialization"] else None
            key = (l["item_text"].strip().lower(), l["test"]["nci_code"], sp)
            pats.setdefault(key, []).append(l)
    hi.sort(key=lambda l: hashlib.sha256(l["target"].encode()).hexdigest())
    sample = hi[:math.ceil(len(hi) / 10)]

    def brief(l):
        return {k: l[k] for k in ("protocol_id", "graph_kind", "target", "item_text", "detail_label", "activity_names",
                                  "match_rule", "proposal", "check", "alternatives", "specialization_options")} | {
            "test": l["test"], "specialization": l["specialization"]}

    data = {
        "rules": [{"rule": k, "n": len(v), "protocols": len({l["protocol_id"] for l in v}),
                   "examples": [brief(l) for l in v[:6]],
                   "tests": sorted({f'{l["test"]["testcd"]} {l["test"]["test_name"]}' for l in v})}
                  for k, v in sorted(rules.items())],
        "sample": {"class": "ai-high", "n": len(hi), "rows": [brief(l) for l in sample]},
        "patterns": [{"text": k[0], "nci_code": k[1], "specialization": k[2], "n": len(v),
                      "protocols": sorted({l["protocol_id"] for l in v}), "example": brief(v[0]),
                      "labels": sorted({l["detail_label"] for l in v})[:5],
                      "checks": sorted({l["check"]["reason"] for l in v if l["check"] and
                                        l["check"]["test_verdict"] != "agree"})[:3]}
                     for k, v in sorted(pats.items(), key=lambda x: (-len(x[1]), x[0][0]))],
        "decisions": json.loads(Path(dec_p).read_text())["decisions"] if dec_p != "-" else [],
        "totals": {"rows": len(rows), "rule": sum(len(v) for v in rules.values()), "sample_class": len(hi),
                   "pattern_rows": sum(len(v) for v in pats.values()), "patterns": len(pats)}}
    out_html.write_text(TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")),
                        encoding="utf-8")
    print(out_html, data["totals"])


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>CDISC links · Pattern review</title>
<style>
:root{--blue:#1F4788;--blue2:#2E75B6;--ink:#1f2933;--muted:#5f6b7a;--line:#d9dee5;--bg:#f5f7fa;--ok:#2e7d32;--warn:#c77700;--bad:#c62828}
*{box-sizing:border-box}
body{margin:0;font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
header{background:var(--blue);color:#fff;padding:14px 22px}header h1{margin:0;font-size:20px;font-weight:600}
header .sub{opacity:.85;font-size:13px;margin-top:3px}
.tiles{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;padding:14px 22px}
.tile{background:#fff;border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.tile .k{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}.tile .v{font-size:22px;font-weight:600}
main{display:grid;grid-template-columns:minmax(0,1fr) 420px;gap:12px;padding:0 22px 22px}
.panel{background:#fff;border:1px solid var(--line);border-radius:6px;overflow:auto;max-height:calc(100vh - 190px)}
h2{font-size:15px;margin:0;padding:10px 12px;border-bottom:1px solid var(--line);background:#eef3fa;position:sticky;top:0}
.item{padding:8px 12px;border-bottom:1px solid var(--line)}.item.done{background:#f3faf3}.item.rej{background:#fdf1f1}
.t{font-weight:600}.small{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
.badge{display:inline-block;font-size:11px;padding:0 6px;border-radius:8px;margin-left:4px;border:1px solid var(--blue2);color:var(--blue2)}
.b-bad{border-color:var(--bad);color:var(--bad)}.b-ai{border-color:#6a1b9a;color:#6a1b9a}
button{font:inherit;font-size:12px;padding:2px 8px;border:1px solid var(--line);border-radius:4px;background:#fff;cursor:pointer;margin-right:4px}
button.acc{border-color:var(--ok);color:var(--ok)}button.rej{border-color:var(--bad);color:var(--bad)}
select,input,textarea{font:inherit;font-size:12px;border:1px solid var(--line);border-radius:4px;padding:3px}
textarea{width:100%;height:calc(100vh - 330px);font-family:ui-monospace,Menlo,monospace}input.w{width:100%}
.filters{padding:8px 12px;font-size:12px;border-bottom:1px solid var(--line)}
</style></head><body>
<header><h1>CDISC links · Pattern review across protocols</h1>
<div class="sub">Decide once for what repeats: the always-to-review rules, a sample of high-confidence AI proposals, and text-to-term patterns. A decision applies in every protocol.</div></header>
<div class="tiles" id="tiles"></div>
<main><div class="panel" id="list"></div>
<div class="panel" style="padding:10px 12px"><b>Draft for <code>cdisc_links_pattern_decisions.json</code></b>
<input class="w" id="reviewer" placeholder="reviewer IRI, e.g. your GitHub profile URL" style="margin:6px 0">
<textarea id="draft" readonly></textarea><button id="copy">copy</button> <button id="clear">clear my drafts</button>
<p class="small">This page writes nothing; drafts are kept in this browser until copied. The writers read the sidecar.</p></div></main>
<script>
const D = __DATA__;
const KEY = 'cdisc-links-pattern-review';
let S = JSON.parse(localStorage.getItem(KEY) || '{"drafts":[],"reviewer":""}');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const save = () => localStorage.setItem(KEY, JSON.stringify(S));
const kOf = t => JSON.stringify(t);
const find = t => S.drafts.find(d => kOf(d.target) === kOf(t)) || D.decisions.find(d => kOf(d.target) === kOf(t));
function put(t, c) {
  if (!S.reviewer) { document.getElementById('draft').value = 'Enter the reviewer IRI first.'; return; }
  S.drafts = S.drafts.filter(d => kOf(d.target) !== kOf(t));
  if (c) S.drafts.push(Object.assign({target: t}, c, {by: S.reviewer, at: new Date().toISOString().slice(0, 19) + 'Z'}));
  save(); render();
}
const spec = s => s ? `${esc(s.id)} <span class="small">${esc(s.specimen || '')} ${esc(s.method || '')} ${esc(s.unit || '')}</span>` : '<span class="small">no specialization</span>';
const st = t => { const d = find(t); return d ? ` <span class="badge">${D.decisions.includes(d) ? 'decided' : 'draft'}: ${esc(d.op)}${d.nci_code ? ' → ' + esc(d.nci_code) : ''}${d.specialization !== undefined ? ' spec ' + esc(d.specialization) : ''}</span>` : ''; };
const cls = t => { const d = find(t); return d ? (d.op === 'reject' ? 'item rej' : 'item done') : 'item'; };
function btns(t, ex) {
  let h = `<button class="acc" data-t='${esc(kOf(t))}' data-op="accept">accept</button><button class="rej" data-t='${esc(kOf(t))}' data-op="reject">reject</button>`;
  if (ex && (ex.alternatives.length || ex.specialization_options.length > 1)) {
    h += `<select data-ct='${esc(kOf(t))}'><option value="">test as is</option>${ex.alternatives.map(a => `<option value="${esc(a.nci_code)}">${esc(a.testcd)} ${esc(a.test_name)}</option>`).join('')}</select>`;
    h += `<select data-cs='${esc(kOf(t))}'><option value="__">specialization as is</option><option value="">(none)</option>${ex.specialization_options.map(o => `<option value="${esc(o.id)}">${esc(o.id)} ${esc(o.short_name)}</option>`).join('')}</select>`;
    h += `<button data-t='${esc(kOf(t))}' data-op="change">accept with change</button>`;
  }
  return h + `<button data-t='${esc(kOf(t))}' data-op="undo">undo</button>`;
}
function render() {
  const pd = D.patterns.filter(p => find({pattern: [p.text, p.nci_code, p.specialization]})).length;
  const t = [['Rows to review', D.totals.rows], ['Rule rows / rules', D.totals.rule + ' / ' + D.rules.length],
    ['AI high: sample / class', D.sample.rows.length + ' / ' + D.sample.n], ['Patterns (rows)', D.totals.patterns + ' (' + D.totals.pattern_rows + ')'],
    ['Patterns decided', pd + ' / ' + D.patterns.length]];
  document.getElementById('tiles').innerHTML = t.map(([k, v]) => `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
  let h = '<h2>1 · Rules that always go to review</h2>';
  const RN = {egmode: 'ECG measurement mode: linked to the Aggregate test, Single Beat / Single Measurement as alternative', bp_rule: 'Blood pressure: SYSBP and DIABP for "blood pressure" / "BP" (CDISC has no blood pressure test)'};
  D.rules.forEach(r => { const tg = {rule: r.rule};
    h += `<div class="${cls(tg)}"><div class="t">${esc(RN[r.rule] || r.rule)}${st(tg)}</div><div class="small">${r.n} links in ${r.protocols} protocols; tests: ${esc(r.tests.join(', '))}</div>
      <div class="small">e.g. ${r.examples.map(e => `${esc(e.protocol_id)}: “${esc(e.item_text)}” → ${esc(e.test.testcd)}`).join('; ')}</div>${btns(tg)}</div>`; });
  h += `<h2>2 · AI proposals, high confidence: sample of ${D.sample.rows.length} of ${D.sample.n}</h2>`;
  D.sample.rows.forEach(e => { const tg = {sample_row: [e.graph_kind, e.target, e.test.nci_code]};
    h += `<div class="${cls(tg)}"><div class="t">“${esc(e.item_text)}” → ${esc(e.test.testcd)} ${esc(e.test.test_name)} <span class="badge">${esc(e.protocol_id)}</span>${st(tg)}</div>
      <div class="small">${esc(e.detail_label)} · AI: <i>${esc(e.proposal.reason)}</i></div>${btns(tg, e)}</div>`; });
  const ct = {sample_class: D.sample.class};
  h += `<div class="${cls(ct)}"><div class="t">Whole class: all ${D.sample.n} high-confidence AI proposals${st(ct)}</div><div class="small">Decide after the sample; rows you decided above keep their own decision.</div>${btns(ct)}</div>`;
  const f = document.getElementById('pf') ? document.getElementById('pf').value : 'open';
  h += `<h2>3 · Patterns: ${D.patterns.length} (${D.totals.pattern_rows} links), most frequent first</h2><div class="filters">show <select id="pf"><option value="open" ${f === 'open' ? 'selected' : ''}>not decided</option><option value="all" ${f === 'all' ? 'selected' : ''}>all</option></select></div>`;
  D.patterns.forEach(p => { const tg = {pattern: [p.text, p.nci_code, p.specialization]};
    if (f === 'open' && find(tg)) return;
    const e = p.example;
    h += `<div class="${cls(tg)}"><div class="t">“${esc(p.text)}” → ${esc(e.test.testcd)} ${esc(e.test.test_name)} <span class="badge">${p.n}×</span><span class="badge">${esc(e.test.nci_code)}</span>${e.proposal ? `<span class="badge b-ai">AI ${esc(e.proposal.confidence)}</span>` : ''}${p.checks.length ? '<span class="badge b-bad">check flag</span>' : ''}${st(tg)}</div>
      <div class="small">specialization: ${spec(e.specialization)} · rule ${esc(e.match_rule)} · ${esc(p.labels.join('; '))}</div>
      <div class="small">${esc(p.protocols.join(', '))}</div>
      ${e.proposal ? `<div class="small">AI: <i>${esc(e.proposal.reason)}</i></div>` : ''}${p.checks.map(c => `<div class="small" style="color:var(--bad)">check: ${esc(c)}</div>`).join('')}
      ${btns(tg, e)}</div>`; });
  document.getElementById('list').innerHTML = h;
  document.getElementById('pf').onchange = render;
  document.querySelectorAll('button[data-op]').forEach(b => b.onclick = () => {
    const t = JSON.parse(b.dataset.t), op = b.dataset.op;
    if (op === 'undo') return put(t, null);
    if (op !== 'change') return put(t, {op});
    const c = {op: 'change'}, a = document.querySelector(`select[data-ct='${CSS.escape(b.dataset.t)}']`).value, s = document.querySelector(`select[data-cs='${CSS.escape(b.dataset.t)}']`).value;
    if (a) c.nci_code = a; if (s !== '__') c.specialization = s || null;
    if (Object.keys(c).length === 1) { document.getElementById('draft').value = 'Nothing changed: choose another test or specialization.'; return; }
    put(t, c);
  });
  const n0 = D.decisions.length;
  document.getElementById('draft').value = JSON.stringify({schema_name: 'cdisc-links-pattern-decisions', schema_version: '1.0',
    decisions: D.decisions.concat(S.drafts.map((d, k) => Object.assign({id: 'pdec-' + String(n0 + k + 1).padStart(4, '0')}, d)))}, null, 2);
}
document.getElementById('reviewer').value = S.reviewer;
document.getElementById('reviewer').oninput = e => { S.reviewer = e.target.value; save(); };
document.getElementById('copy').onclick = () => navigator.clipboard.writeText(document.getElementById('draft').value);
document.getElementById('clear').onclick = () => { S.drafts = []; save(); render(); };
render();
</script></body></html>
"""

if __name__ == "__main__":
    main()
