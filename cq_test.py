"""Competency questions as tests over the published graphs (queries/cq/*.rq).

    python3 cq_test.py COLLECTIONS_ROOT [--update-counts] [PID ...]

COLLECTIONS_ROOT is a checkout of soa-tables-collections. For each protocol (all with a doc-transcript structure
graph, or the PIDs given) the program loads its published graphs (doc-transcript/rdf, aspects/rdf, soa-tables facts)
into one Oxigraph store, union default graph, and runs every competency question. Two kinds of test:
- counts: the number of answer rows per question and protocol must equal queries/cq/expected/counts.tsv. A change
  fails until the counts file is updated on purpose (--update-counts writes it from this run). Counts catch change,
  not error.
- frozen answers: queries/cq/expected/{cq}_{pid}.tsv, checked by a person against the PDF. The answer rows whose first
  column (the Activity, for per-Activity questions) is in that file must equal the file's rows, in any order.
Prints one line per failure and a summary; exit status 1 when any test fails. Needs pyoxigraph (tested with 0.5.14).
"""
import csv
import sys
from pathlib import Path

import pyoxigraph as ox

HERE = Path(__file__).resolve().parent
CQ_DIR = HERE / "queries" / "cq"
EXPECTED = CQ_DIR / "expected"
COUNTS = EXPECTED / "counts.tsv"


def protocols(root, only):
    for s in sorted(root.glob("collections/*/protocols/*/doc-transcript/rdf/*_structure.trig")):
        pid = s.name[:-len("_structure.trig")]
        if not only or pid in only:
            yield pid, s.parent.parent.parent


def load(pdir, pid):
    store = ox.Store()
    files = (sorted((pdir / "doc-transcript" / "rdf").glob("*.trig")) + sorted((pdir / "aspects" / "rdf").glob("*.trig"))
             + [pdir / "soa-tables" / "rdf" / f"{pid}_facts.trig"])
    for f in files:
        store.bulk_load(path=str(f), format=ox.RdfFormat.TRIG)
    return store


def answer(store, query):
    res = store.query(query, use_default_graph_as_union=True)
    names = [v.value for v in res.variables]
    rows = [tuple("" if r[n] is None else r[n].value for n in names) for r in res]
    return names, rows


def main():
    args = sys.argv[1:]
    update = "--update-counts" in args
    args = [a for a in args if a != "--update-counts"]
    root, only = Path(args[0]), set(args[1:])
    cqs = [(p.stem, p.read_text()) for p in sorted(CQ_DIR.glob("cq*.rq"))]
    expected_counts = {}
    if COUNTS.exists() and not update:
        with open(COUNTS, newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                expected_counts[(r["cq"], r["protocol_id"])] = int(r["rows"])
    counts = []
    failures = []
    frozen_checked = 0
    for pid, pdir in protocols(root, only):
        store = load(pdir, pid)
        for name, query in cqs:
            cols, rows = answer(store, query)
            counts.append({"cq": name, "protocol_id": pid, "rows": len(rows)})
            exp = expected_counts.get((name, pid))
            if not update and exp is None:
                failures.append(f"{pid} {name}: no expected count")
            elif not update and exp != len(rows):
                failures.append(f"{pid} {name}: {len(rows)} rows, expected {exp}")
            fz = EXPECTED / f"{name}_{pid}.tsv"
            if fz.exists():
                frozen_checked += 1
                with open(fz, newline="") as fh:
                    rd = csv.reader(fh, delimiter="\t")
                    head = next(rd)
                    want = sorted(tuple(r) for r in rd)
                if head != cols:
                    failures.append(f"{pid} {name}: frozen columns {head} differ from {cols}")
                    continue
                keys = {r[0] for r in want}
                got = sorted(r for r in rows if r[0] in keys)
                if got != want:
                    failures.append(f"{pid} {name}: frozen answer differs ({len(set(got) - set(want))} rows new, "
                                    f"{len(set(want) - set(got))} rows missing)")
        print(pid, "done", flush=True)
    if update:
        if only:
            raise SystemExit("--update-counts writes the whole counts file: run it on all protocols")
        with open(COUNTS, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["cq", "protocol_id", "rows"], delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(sorted(counts, key=lambda r: (r["cq"], r["protocol_id"])))
        print(f"wrote {COUNTS}")
    for f in failures:
        print("FAIL", f)
    print(f"{len({c['protocol_id'] for c in counts})} protocols, {len(cqs)} questions, "
          f"{frozen_checked} frozen answers checked, {len(failures)} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
