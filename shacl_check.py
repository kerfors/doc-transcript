"""Validate published graphs against the SHACL shapes of documents/promise.md (shapes/graph_shapes.ttl, link_shapes.ttl).

    python3 shacl_check.py COLLECTIONS_ROOT OUT_CSV [PID ...]

COLLECTIONS_ROOT is a checkout of soa-tables-collections. For each protocol (all with a doc-transcript structure graph,
or the PIDs given):
- each published doc-transcript graph (doc-transcript/rdf/*.trig, aspects/rdf/*.trig), one named graph at a time,
  against graph_shapes.ttl; a shape there sees only that graph (promises 1, 2, 3, 5, 6, 7);
- the union of those graphs and the soa-tables facts graph (soa-tables/rdf/{pid}_facts.trig) against
  link_shapes.ttl (promises 2, 4, 7).
pyshacl validates each named graph of a dataset separately, so the program builds each data graph itself.
Writes one row per violation to OUT_CSV and prints a count per shape. Exit status 1 when there is any violation.
Needs rdflib and pyshacl (tested with rdflib 7.6.0, pyshacl 0.40.2).
"""
import csv
import sys
from collections import Counter
from pathlib import Path

from pyshacl import validate
from rdflib import Dataset, Graph, Namespace
from rdflib.namespace import RDF, SH

HERE = Path(__file__).resolve().parent
GRAPH_SHAPES = Graph().parse(HERE / "shapes" / "graph_shapes.ttl")
LINK_SHAPES = Graph().parse(HERE / "shapes" / "link_shapes.ttl")


def violations(data, shapes):
    conforms, report, _ = validate(data, shacl_graph=shapes, advanced=True, inference="none",
                                   allow_warnings=False)
    if conforms:
        return []
    out = []
    for r in report.subjects(RDF.type, SH.ValidationResult):
        shape = report.value(r, SH.sourceShape)
        parent = shapes.value(None, SH.property, shape)
        out.append({"shape": str(parent if parent is not None else shape).rsplit("/", 1)[-1],
                    "focus": str(report.value(r, SH.focusNode)),
                    "value": str(report.value(r, SH.value) or ""),
                    "message": str(report.value(r, SH.resultMessage) or "")})
    return out


def protocols(root, only):
    for s in sorted(root.glob("collections/*/protocols/*/doc-transcript/rdf/*_structure.trig")):
        pid = s.name[:-len("_structure.trig")]
        if not only or pid in only:
            yield pid, s.parent.parent.parent


def main():
    root, out_csv, only = Path(sys.argv[1]), Path(sys.argv[2]), set(sys.argv[3:])
    rows = []
    n = 0
    for pid, pdir in protocols(root, only):
        n += 1
        files = sorted((pdir / "doc-transcript" / "rdf").glob("*.trig")) + sorted((pdir / "aspects" / "rdf").glob("*.trig"))
        union = Graph()
        for f in files:
            ds = Dataset()
            ds.parse(f, format="trig")
            for g in ds.graphs():
                if len(g) == 0:
                    continue
                one = Graph()
                for t in g:
                    one.add(t)
                    union.add(t)
                for v in violations(one, GRAPH_SHAPES):
                    rows.append({"protocol_id": pid, "file": f.name, "graph": str(g.identifier), **v})
        facts = Dataset()
        facts.parse(pdir / "soa-tables" / "rdf" / f"{pid}_facts.trig", format="trig")
        for g in facts.graphs():
            for t in g:
                union.add(t)
        for v in violations(union, LINK_SHAPES):
            rows.append({"protocol_id": pid, "file": "(union)", "graph": "", **v})
        print(pid, "violations", sum(1 for r in rows if r["protocol_id"] == pid), flush=True)
    with open(out_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["protocol_id", "file", "graph", "shape", "focus", "value", "message"])
        w.writeheader()
        w.writerows(rows)
    print(f"{n} protocols, {len(rows)} violations")
    for (shape, msg), c in sorted(Counter((r["shape"], r["message"].split(":")[0]) for r in rows).items()):
        print(f"  {c:6d}  {shape}  {msg}")
    sys.exit(1 if rows else 0)


if __name__ == "__main__":
    main()
