"""Pre-publish gate: SHACL shapes and competency-question tests on the collections tree as it will be published.

    python3 publish_gate.py COLLECTIONS_ROOT OUT_DIR PID [PID ...]

Run it before files are staged in soa-tables-collections. COLLECTIONS_ROOT is the tree after the planned commit: a
checkout of soa-tables-collections at the latest main with the new files laid over it. The PIDs are the protocols
the commit changes.
- shacl_check.py on each given protocol (a shape sees one protocol at a time, so an unchanged protocol keeps its
  result), four at a time;
- cq_test.py on all protocols (row counts against queries/cq/expected/counts.tsv, and the frozen answers).
A count change the republish intends passes only after counts.tsv is updated on purpose (cq_test.py --update-counts)
and committed in doc-transcript; run the gate again then.
Writes OUT_DIR/shacl/{pid}.csv, OUT_DIR/cq_test.txt and OUT_DIR/gate.txt, one line for the collections commit
message (doc-transcript commit, protocols, violations, CQ failures). Exit status 1 when the gate fails.
"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def shacl(root, out, pid):
    csv_path = out / "shacl" / f"{pid}.csv"
    subprocess.run([sys.executable, str(HERE / "shacl_check.py"), str(root), str(csv_path), pid],
                   capture_output=True, text=True)
    with open(csv_path) as fh:
        return pid, sum(1 for _ in fh) - 1


def main():
    root, out, pids = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
    if not pids:
        raise SystemExit("give the PIDs of the protocols the commit changes")
    for pid in pids:
        if not list(root.glob(f"collections/*/protocols/{pid}/doc-transcript/rdf/{pid}_structure.trig")):
            raise SystemExit(f"{pid}: no structure graph under {root}")
    (out / "shacl").mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "-C", str(HERE), "describe", "--always", "--dirty", "--abbrev=40", "--exclude=*"],
                            capture_output=True, text=True, check=True).stdout.strip()
    with ThreadPoolExecutor(4) as ex:
        shacl_counts = dict(ex.map(lambda p: shacl(root, out, p), pids))
    for pid in pids:
        print(pid, "SHACL violations", shacl_counts[pid], flush=True)
    cq = subprocess.run([sys.executable, str(HERE / "cq_test.py"), str(root)], capture_output=True, text=True)
    (out / "cq_test.txt").write_text(cq.stdout + cq.stderr)
    cq_fail = [line for line in cq.stdout.splitlines() if line.startswith("FAIL")]
    for line in cq_fail:
        print(line)
    print(cq.stdout.strip().splitlines()[-1])
    violations = sum(shacl_counts.values())
    ok = violations == 0 and cq.returncode == 0
    line = (f"Publish gate {'passed' if ok else 'FAILED'} (doc-transcript {commit}): SHACL on {len(pids)} protocols, "
            f"{violations} violations; CQ tests on all protocols, {len(cq_fail)} failures.")
    (out / "gate.txt").write_text(line + "\n")
    print(line)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
