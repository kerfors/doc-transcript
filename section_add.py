"""Section links for units that are new in a republished transcript, added beside the published section links.

When a layout rule changes the transcript (for example a sub-heading now nested under "Exclusion Criteria"), some
printed units become eligibility, objective/endpoint or safety units that the published section-link run never saw.
A full re-run of section_link.py would read every unit again and renumber every entry. Instead:
  1. section_candidates.py on the new build, filtered to the new units (CANDIDATES_JSON);
  2. section_link.py on those units only (SECTION_LINKS_JSON);
  3. this step: section_write.py's own writer is run on them against the published graph, and only what it writes
     for the new units is kept: their entries get the next free numbers per kind ({kind}-NNN after the highest
     published one), and their run is {graph}/section-links-run-2 (its own PROV: model, prompt, request ids, inputs).
     Every published triple stays as it is; earlier triples of run 2 are replaced. The view JSON gets the new
     entries and links; the Activity rows' section status is computed again over the old and new section links.

Usage: python3 section_add.py ACTIVITY_DETAILS_TRIG VIEW_JSON SECTION_LINKS_JSON CONSOLIDATED_JSON FACTS_TRIG
                              DECISIONS_JSON PRODUCER_COMMIT OUT_DIR
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from rdflib import Dataset, URIRef

from section_write import KINDS

HERE = Path(__file__).resolve().parent


def main():
    trig_p, view_p, sl_p, cons_p, facts_p, dec_p, producer, out_dir = sys.argv[1:9]
    view = json.loads(Path(view_p).read_text())
    pid, base = view["protocol_id"], view["graph"]
    run1, run2 = base + "/section-links-run", base + "/section-links-run-2"

    pub = Dataset()
    pub.parse(trig_p, format="trig")
    g = pub.graph(URIRef(base))
    old2 = [t for t in g if any(str(x).startswith(run2) for x in t)
            or str(t[0]).startswith(base + "/section-review/run2-")]
    added_before = {str(t[0]).rsplit("/", 1)[1] for t in g if str(t[2]) == run2 and str(t[0]).count("/") == base.count("/") + 1}
    for t in old2:
        g.remove(t)
    for eid in added_before:  # entries of an earlier run 2
        for t in [t for t in g if str(t[0]).startswith(f"{base}/{eid}")]:
            g.remove(t)
    last = {}
    for s in set(g.subjects()):
        m = re.fullmatch(re.escape(base) + r"/(" + "|".join(KINDS) + r")-(\d{3})", str(s))
        if m:
            last[m.group(1)] = max(last.get(m.group(1), 0), int(m.group(2)))
    view["entries"] = {k: v for k, v in view["entries"].items() if k not in added_before}
    for r in view["rows"]:
        if r["kind"] == "activity":
            r["links"] = [l for l in r["links"] if l["entry_id"] not in added_before]

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, str(HERE / "section_write.py"), trig_p, view_p, sl_p, cons_p, facts_p, dec_p,
                        producer, tmp], check=True)
        new = Dataset()
        new.parse(Path(tmp) / f"{pid}_activity_details.trig", format="trig")
        nview = json.loads((Path(tmp) / f"{pid}_activity_review.json").read_text())

    rename = {}
    for eid in sorted(nview["entries"]):
        if eid.startswith(KINDS):
            kind, n = eid.rsplit("-", 1)
            last[kind] = last.get(kind, 0) + 1
            rename[eid] = f"{kind}-{last[kind]:03d}"

    def ren(x):
        if not isinstance(x, URIRef):
            return x
        s = str(x)
        if s == base or not s.startswith(base + "/"):
            return x
        if s.startswith(run1):
            return URIRef(run2 + s[len(run1):])
        if s.startswith(base + "/section-review/"):
            return URIRef(base + "/section-review/run2-" + s[len(base + "/section-review/"):])
        m = re.match(re.escape(base) + r"/((?:" + "|".join(KINDS) + r")-\d{3})(.*)$", s)
        if m and m.group(1) in rename:
            return URIRef(f"{base}/{rename[m.group(1)]}{m.group(2)}")
        return x

    ng = new.graph(URIRef(base))
    for s, p, o in ng:
        keep = (str(s).startswith(run1) or str(o) == run1 and str(s) == base
                or str(s).startswith(base + "/section-review/")
                or any(str(s).startswith(f"{base}/{e}") for e in rename))
        if keep:
            g.add((ren(s), p, ren(o)))

    # view: new entries and links under their new ids, section status over old and new links
    for eid, neid in rename.items():
        view["entries"][neid] = nview["entries"][eid]
    by_x = {r["xact_id"]: r for r in view["rows"] if r["kind"] == "activity"}
    nlinks = [(r, l) for r in nview["rows"] if r["kind"] == "activity" for l in r["links"] if l["entry_id"] in rename]
    for nr, l in nlinks:
        l = dict(l, entry_id=rename[l["entry_id"]])
        r = by_x.get(nr["xact_id"])
        if r is None:
            r = {k: nr[k] for k in ("kind", "xact_id", "activity", "iri")}
            r.update({"status": None, "auto": True, "why_review": [], "links": [], "spot_check": False})
            by_x[nr["xact_id"]] = r
            view["rows"].append(r)
        r["links"].append(l)
    for x, r in by_x.items():
        sec = [l for l in r["links"] if l["entry_id"].startswith(KINDS)]
        if not any(l["entry_id"] in rename.values() for l in sec):
            continue
        sts = {l["status"] for l in sec}
        ctx_status = r["status"] if any(not l["entry_id"].startswith(KINDS) for l in r["links"]) else None
        open_ = "to review" in sts
        r["section_status"] = ("to review" if open_ else "auto-accepted" if sts == {"auto-accepted"} else
                               "rejected" if sts == {"rejected"} else "accepted" if sts <= {"accepted", "auto-accepted"}
                               else "partly decided")
        if open_:
            r["why_review"] = sorted(set(r["why_review"]) | {"AI link from " + l["entry_id"].rsplit("-", 1)[0]
                                                            for l in sec if l["status"] == "to review"})
            r["status"] = "to review" if ctx_status in (None, "auto-accepted", "to review") else "partly decided"
            r["auto"] = False
        elif ctx_status is None:
            r["status"] = r["section_status"]
        r["spot_check"] = bool(r.get("spot_check")) or any(l["spot_check"] for l in sec if l["status"] == "to review")
    view["rows"] = sorted([r for r in view["rows"] if r["kind"] == "activity"], key=lambda r: r["xact_id"]) + \
        [r for r in view["rows"] if r["kind"] != "activity"]
    view["section_links_2"] = {"generated_at": nview["section_links"]["generated_at"], "producer_commit": producer,
                               "rule_version": nview["section_links"]["rule_version"],
                               "model": nview["section_links"]["model"], "entries": sorted(rename.values())}

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    one = Dataset()
    for p, ns in pub.namespaces():
        one.bind(p, ns)
    og = one.graph(URIRef(base))
    for t in g:
        og.add(t)
    one.serialize(out / f"{pid}_activity_details.trig", format="trig")
    (out / f"{pid}_activity_review.json").write_text(json.dumps(view, indent=1, ensure_ascii=False))
    print(pid, "added entries", rename)


if __name__ == "__main__":
    main()
