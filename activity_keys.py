"""Activity details: the label check of the links to soa-tables Activities.

Usage:
    python3 activity_keys.py add GRAPH_TRIG FACTS_TRIG OUT_DIR
    python3 activity_keys.py check GRAPH_TRIG CONSOLIDATED_JSON FACTS_TRIG

A link stores the Activity IRI ({M}/soa-tables-v1/u-tNN-rNNN) and, with ct:activityQualifiedKey, the Activity's
st:qualifiedKey (parent::name) in the facts the link was made from. soa-tables promises that an IRI under
soa-tables-v{k} never names another Activity; the key lets a consumer check that instead of trusting it.

add    one time, for graphs written before activity_write.py wrote the key: fails unless the graph's recorded
       input/facts ct:sha256 equals the sha256 of FACTS_TRIG; adds the key to every ct:ActivityLink and a further generating activity
       {graph}/activity-keys (prov:used input/facts, ct:producerCommit). Nothing else in the graph changes.
check  if the graph's recorded input/consolidated ct:sha256 equals the sha256 of CONSOLIDATED_JSON, the links were made
       from these facts: pass. Otherwise every link's key is compared with st:qualifiedKey of its Activity IRI in
       FACTS_TRIG; an IRI that is gone or names another key fails (exit 1) and is listed.
"""
import hashlib
import subprocess
import sys
from pathlib import Path

from rdflib import Dataset, Literal, Namespace, URIRef
from rdflib.namespace import PROV, RDF

CT = Namespace("https://kerfors.github.io/doc-transcript/id/terms/")
ST = Namespace("https://kerfors.github.io/soa-tables/id/terms/")


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def details_graph(path):
    ds = Dataset()
    ds.parse(path, format="trig")
    gs = [g for g in ds.graphs() if (g.identifier, RDF.type, CT.ActivityDetails) in g]
    if len(gs) != 1:
        raise SystemExit(f"{path}: expected one ct:ActivityDetails graph, found {len(gs)}")
    return ds, gs[0]


def recorded(g, name):
    v = g.value(URIRef(f"{g.identifier}/input/{name}"), CT.sha256)
    if v is None:
        raise SystemExit(f"{g.identifier}: no recorded input/{name} sha256")
    return str(v)


def facts_keys(path):
    ds = Dataset(default_union=True)
    ds.parse(path, format="trig")
    return {str(a): str(ds.value(a, ST.qualifiedKey)) for a in ds.subjects(RDF.type, ST.UnifiedActivity)}


def add(graph_p, facts_p, out_dir):
    ds, g = details_graph(graph_p)
    if recorded(g, "facts") != sha256_file(facts_p):
        raise SystemExit(f"{graph_p}: recorded input/facts sha256 is not the sha256 of {facts_p}")
    keys = facts_keys(facts_p)
    links = list(g.subjects(RDF.type, CT.ActivityLink))
    for lnk in links:
        if g.value(lnk, CT.activityQualifiedKey) is not None:
            raise SystemExit(f"{lnk}: already has ct:activityQualifiedKey")
        g.add((lnk, CT.activityQualifiedKey, Literal(keys[str(g.value(lnk, CT.activity))])))
    here = Path(__file__).resolve().parent
    if subprocess.check_output(["git", "-C", str(here), "status", "--porcelain", "--untracked-files=no"], text=True).strip():
        raise SystemExit("doc-transcript has uncommitted changes; commit first so ct:producerCommit names this code")
    commit = subprocess.check_output(["git", "-C", str(here), "rev-parse", "HEAD"], text=True).strip()
    run = URIRef(f"{g.identifier}/activity-keys")
    g.add((run, RDF.type, PROV.Activity))
    g.add((run, PROV.used, URIRef(f"{g.identifier}/input/facts")))
    g.add((run, CT.producerCommit, Literal(commit)))
    g.add((g.identifier, PROV.wasGeneratedBy, run))
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    out = Path(out_dir) / Path(graph_p).name
    ds.serialize(destination=out, format="trig")
    print(f"{Path(graph_p).name} keys added {len(links)}")


def check(graph_p, cons_p, facts_p):
    ds, g = details_graph(graph_p)
    if recorded(g, "consolidated") == sha256_file(cons_p):
        print(f"{Path(graph_p).name} pass: consolidated input unchanged")
        return
    keys = facts_keys(facts_p)
    bad = []
    links = list(g.subjects(RDF.type, CT.ActivityLink))
    for lnk in links:
        iri, key = str(g.value(lnk, CT.activity)), str(g.value(lnk, CT.activityQualifiedKey))
        if keys.get(iri) != key:
            bad.append((iri, key, keys.get(iri)))
    if bad:
        for iri, key, now in sorted(set(bad)):
            print(f"FAIL {iri}: link made for {key!r}, facts now {now!r}")
        raise SystemExit(f"{Path(graph_p).name} fail: {len(bad)} of {len(links)} links")
    print(f"{Path(graph_p).name} pass: consolidated input changed, all {len(links)} link keys match the facts")


if __name__ == "__main__":
    if sys.argv[1] == "add" and len(sys.argv) == 5:
        add(*sys.argv[2:5])
    elif sys.argv[1] == "check" and len(sys.argv) == 5:
        check(*sys.argv[2:5])
    else:
        raise SystemExit(__doc__)
