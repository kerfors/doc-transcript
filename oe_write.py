"""Objectives and endpoints, step 3: write the checked reading as an aspect graph, a review sheet and a text view.

Graph {file}/objectives-endpoints-v1 (separate, additive; nothing else changes):
  {G}/{P}/L{k} ct:PrintedLevel, {G}/{P}/O{k} ct:PrintedObjective, {G}/{P}/E{k} ct:PrintedEndpoint  ({P} = printing)
      ct:label (verbatim), ct:foundIn (transcript elements, printed order), ct:inSection (heading of the printing),
      ct:printedUnder (level -> level it is printed inside, objective -> level, endpoint -> objective or level), ct:roleFoundIn + ct:roleLabel (the
      element and the words, verbatim, that say it is an objective or endpoint: read by the reader, kept when they are
      words of that element), ct:position (printed order in the printing), ct:reviewStatus,
      ct:autoAcceptedBy (program rule), ct:treeCheckVerdict / ct:treeCheckReason (independent AI check)
      ct:readWithOverride (an accepted override its units were read through, e.g. splitColumns: the unit is one
      column of its element's printed lines)
  {G}/pl/{k} ct:LinkPlacement  ct:placesLink (O/E Activity link of the Activity details graph), ct:placedOn (objective
      or endpoint), ct:quote + ct:quoteSha256 (the link's quote), ct:reviewStatus, ct:autoAcceptedBy
  ct:samePrintedLabelAs between levels / objectives / endpoints of two printings whose labels are equal (program).
Lines whose program checks failed are not written (findings in the review sheet); nor is a line under an unwritten
parent. A placement is auto-accepted when its quote is printed in exactly one objective or endpoint of the unit the
link was found in; several -> toReview on the first in printed order; none -> finding.

Usage: python3 oe_write.py INPUTS_JSON READ_JSON VERIFY_JSON PRODUCER OUT_DIR
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, XSD

from lab_align import quote_hash
from tree_read import found_in, norm

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
STATUS = {"auto-accepted": "autoAccepted", "ai-confirmed": "aiConfirmed", "toReview": "toReview"}
CLASS = {"level": CT.PrintedLevel, "objective": CT.PrintedObjective, "endpoint": CT.PrintedEndpoint}


def local(iri):
    return str(iri).rsplit("/el/", 1)[-1]


def main():
    in_p, read_p, ver_p, producer, out_dir = sys.argv[1:6]
    d = json.loads(Path(in_p).read_text())
    rd = json.loads(Path(read_p).read_text())
    vd = json.loads(Path(ver_p).read_text())
    if vd["read_sha256"] != hashlib.sha256(Path(read_p).read_bytes()).hexdigest():
        raise SystemExit("VERIFY_JSON was made from another READ_JSON")
    if rd["inputs_sha256"] != hashlib.sha256(Path(in_p).read_bytes()).hexdigest():
        raise SystemExit("READ_JSON was made from another INPUTS_JSON")
    pid = d["protocol_id"]
    units = {u["id"]: u for u in d["units"]}
    prs = {p["id"]: p for p in d["printings"]}
    file_iri = d["printings"][0]["element"].rsplit("/el/", 1)[0]
    base = file_iri + "/objectives-endpoints-v1"
    G = URIRef(base)
    ds = Dataset()
    ds.bind("ct", CT), ds.bind("prov", PROV), ds.bind("dct", DCTERMS)
    g = ds.graph(G)
    run = URIRef(base + "/run")
    g.add((G, RDF.type, CT.ObjectivesEndpoints))
    g.add((G, CT.aboutFile, URIRef(file_iri)))
    g.add((G, PROV.wasGeneratedBy, run))
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, CT.producerCommit, Literal(producer)))
    g.add((run, CT.oeInputsRuleVersion, Literal(d["rule_version"])))
    g.add((run, CT.oeModel, Literal(rd["model"])))
    g.add((run, CT.oePromptSha256, Literal(rd["prompt_sha256"])))
    g.add((run, PROV.startedAtTime, Literal(rd["generated_at"], datatype=XSD.dateTime)))
    for r in rd["requests"]:
        g.add((run, CT.oeRequestId, Literal(r["request_id"])))
    g.add((run, CT.treeCheckModel, Literal(vd["model"])))
    g.add((run, CT.treeCheckPromptSha256, Literal(vd["prompt_sha256"])))
    for r in vd["requests"]:
        g.add((run, CT.treeCheckRequestId, Literal(r["request_id"])))
    for name, x in list(d["inputs"].items()) + [("read", {"sha256": hashlib.sha256(Path(read_p).read_bytes()).hexdigest()}),
                                                ("check", {"sha256": hashlib.sha256(Path(ver_p).read_bytes()).hexdigest()})]:
        u = URIRef(f"{base}/input/{name}")
        g.add((run, PROV.used, u))
        g.add((u, CT.sha256, Literal(x["sha256"])))

    rows, view = [], []
    iri_of = {}
    written = []
    for p in rd["printings"]:
        P = p["printing"]
        pr = prs[P]
        lines = p["lines"]
        for r in lines:
            v = vd["verdicts"].get(f"{P}|{r['id']}")
            if v is not None and r["status"] == "toReview":
                r["ai_check"], r["ai_reason"] = v["verdict"], v["reason"]
                if v["verdict"] == "confirm":
                    r["status"] = "ai-confirmed"
        ok = {""}
        grown = True
        while grown:
            grown = False
            for r in lines:
                if r["check"] == "pass" and r["id"] not in ok and r["parent"] in ok:
                    ok.add(r["id"])
                    grown = True
        for r in lines:
            if r["check"] == "pass" and r["id"] not in ok:
                r["check"], r["status"] = "parent not written", "finding"
        order = {uid: k for k, uid in enumerate(pr["units"])}
        for r in sorted([r for r in lines if r["check"] == "pass"], key=lambda r: order[r["units"][0]]):
            iri_of[(P, r["id"])] = URIRef(f"{base}/{P}/{r['id']}")
            written.append((P, r))
        for k, (P2, r) in enumerate([w for w in written if w[0] == P], start=1):
            N = iri_of[(P, r["id"])]
            g.add((N, RDF.type, CLASS[r["kind"]]))
            g.add((N, CT.label, Literal(r["label"])))
            for el in r["elements"]:
                g.add((N, CT.foundIn, URIRef(el)))
            for ov in sorted({units[x]["split_by"] for x in r["units"] if units[x].get("split_by")}):
                g.add((N, CT.readWithOverride, URIRef(ov)))
            g.add((N, CT.inSection, URIRef(pr["element"])))
            g.add((N, CT.position, Literal(k)))
            if r["parent"]:
                g.add((N, CT.printedUnder, iri_of[(P, r["parent"])]))
            u = units[r["units"][0]]
            if r.get("role_ok"):
                g.add((N, CT.roleFoundIn, URIRef(units[r["role_unit"]]["element"])))
                g.add((N, CT.roleLabel, Literal(r["role_words"])))
            g.add((N, CT.reviewStatus, CT["ReviewStatus-" + STATUS[r["status"]]]))
            if r["auto_by"]:
                g.add((N, CT.autoAcceptedBy, Literal(r["auto_by"])))
            if r.get("ai_check"):
                g.add((N, CT.treeCheckVerdict, Literal(r["ai_check"])))
                g.add((N, CT.treeCheckReason, Literal(r["ai_reason"])))
        labels = {r["id"]: r["label"] for r in lines}
        for r in lines:
            rows.append({"protocol_id": pid, "printing": f"{P} {pr['heading']}", "line": r["id"], "kind": r["kind"],
                         "status": r["status"], "rule_or_check": r["auto_by"] or r.get("ai_check", "") or r["check"],
                         "parent": f"{r['parent']} {labels.get(r['parent'], '')}".strip(), "label": r["label"],
                         "pages": " ".join(sorted({str(units[x]["page"]) for x in r["units"] if x in units})),
                         "elements": " ".join(local(e) for e in r["elements"]), "ai_check_reason": r.get("ai_reason", ""),
                         "role_words": r.get("role_words", "") if r.get("role_ok") else "",
                         "role_check": "" if r["kind"] == "level" else ("pass" if r.get("role_ok") else
                                                                         ("none" if not r.get("role_words") else "fail"))})
        view.append(f"== {P} {pr['heading']}  ({p['answer']['reason']})")
        kids = {}
        for r in lines:
            if r["check"] == "pass":
                kids.setdefault(r["parent"], []).append(r)

        def show(pid_, depth):
            for r in kids.get(pid_, []):
                view.append(f"{'  ' * depth}[{r['kind'][0].upper()} {STATUS[r['status']] if r['status'] in STATUS else r['status']}] {r['label']}")
                show(r["id"], depth + 1)
        show("", 0)
        for r in lines:
            if r["check"] != "pass":
                view.append(f"  FINDING {r['kind']} {r['id']} ({r['check']}): {r['label']}")

    # same label in two printings
    by_label = {}
    for P, r in written:
        by_label.setdefault((r["kind"], norm(r["label"])), []).append(iri_of[(P, r["id"])])
    for xs in by_label.values():
        prs_seen = {str(x).rsplit("/", 2)[-2] for x in xs}
        if len(prs_seen) > 1:
            for a in xs:
                for b in xs:
                    if a != b and str(a).rsplit("/", 2)[-2] != str(b).rsplit("/", 2)[-2]:
                        g.add((a, CT.samePrintedLabelAs, b))

    # link placements
    ents = [(P, r) for P, r in written if r["kind"] in ("objective", "endpoint")]
    k = 0
    placed_rows = []
    for lk in d["links"]:
        if not lk["printing"]:
            placed_rows.append({"protocol_id": pid, "link": lk["link"].rsplit("/activity-details-v1/", 1)[-1],
                                "activity": lk["name"], "link_status": lk["status"], "quote": "",
                                "status": "not placed", "placed_on": "", "kind": "",
                                "note": f"link from outside the O/E printings: {lk['entry_label']}"})
            continue
        fl = [local(f) for f in lk["found_in"]]
        done = set()
        for q in lk["quotes"]:
            inside = [(P, r) for P, r in ents if P == lk["printing"] and found_in(q, r["label"]) and
                      any(local(e) == f or local(e).startswith(f + "-") for e in r["elements"] for f in fl)]
            row = {"protocol_id": pid, "link": lk["link"].rsplit("/activity-details-v1/", 1)[-1],
                   "activity": lk["name"], "link_status": lk["status"], "quote": q}
            if not inside:
                placed_rows.append({**row, "status": "finding", "placed_on": "", "kind": "",
                                    "note": "quote printed in no objective or endpoint read in the link's unit"})
                continue
            P, r = inside[0]
            if (lk["link"], r["id"], P) in done:
                continue
            done.add((lk["link"], r["id"], P))
            k += 1
            L = URIRef(f"{base}/pl/{k}")
            g.add((L, RDF.type, CT.LinkPlacement))
            g.add((L, CT.placesLink, URIRef(lk["link"])))
            g.add((L, CT.placedOn, iri_of[(P, r["id"])]))
            g.add((L, CT.quote, Literal(q)))
            g.add((L, CT.quoteSha256, Literal(quote_hash(q))))
            auto = len(inside) == 1
            g.add((L, CT.reviewStatus, CT["ReviewStatus-" + ("autoAccepted" if auto else "toReview")]))
            if auto:
                g.add((L, CT.autoAcceptedBy, Literal("quote in one entity label")))
            placed_rows.append({**row, "status": "autoAccepted" if auto else "toReview",
                                "placed_on": f"{P}/{r['id']}", "kind": r["kind"],
                                "note": "" if auto else f"quote in {len(inside)} labels: " +
                                ", ".join(f"{a}/{b['id']}" for a, b in inside)})

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ds.serialize(destination=out / f"{pid}_objectives_endpoints.trig", format="trig")
    with open(out / f"{pid}_oe_review.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(out / f"{pid}_oe_placements.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["protocol_id", "link", "activity", "link_status", "quote", "status",
                                          "placed_on", "kind", "note"])
        w.writeheader()
        w.writerows(placed_rows)
    (out / f"{pid}_oe_view.txt").write_text("\n".join(view) + "\n")
    st = {}
    for r in rows:
        st[(r["kind"], r["status"])] = st.get((r["kind"], r["status"]), 0) + 1
    pst = {}
    for r in placed_rows:
        pst[(r["kind"], r["status"])] = pst.get((r["kind"], r["status"]), 0) + 1
    print(pid, "triples", len(g), "lines", sorted(st.items()), "placements", sorted(pst.items()))


if __name__ == "__main__":
    main()
