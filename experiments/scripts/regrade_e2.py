#!/usr/bin/env python3
"""Re-grade a finished E2 run with the current grader, without calling any model.

Reads docs/experiments/runs/<run>/calls.jsonl, re-parses the last turn of every trajectory and
grades its final answer again on the sandbox; writes docs/experiments/runs/<run>_regraded/.
The trajectories, tokens, cost and latency are kept as they were.

Usage:
    python docs/experiments/scripts/regrade_e2.py --run e2_opt_v2_val
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import threading

import db
import e2_grade
from common import RUNS, SCRIPTS, load_items

GRADE_KEYS = ("pass", "fail_type", "detail", "sql", "grading", "n_rows", "pass_lenient", "final_kind")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default=None, help="output run name (default: <run>_regraded)")
    args = ap.parse_args()
    src, dst = RUNS / args.run, RUNS / (args.out or f"{args.run}_regraded")
    dst.mkdir(exist_ok=True)
    items = load_items()
    recs = [json.loads(l) for l in (src / "calls.jsonl").read_text().splitlines()]
    old_pass = [bool(r.get("pass")) for r in recs]

    probe = db.Executor()
    known, fp = set(probe.pks), db.fingerprint(probe.conn)
    probe.close()
    local = threading.local()

    def regrade(rec):
        if rec.get("status") != "graded" or rec.get("fail_type") == "no_final_answer":
            return rec
        if not hasattr(local, "ex"):
            local.ex = db.Executor()
        kind, payload = e2_grade.parse_turn(rec["turns"][-1]["reply"], known)
        rec = {k: v for k, v in rec.items() if k not in GRADE_KEYS}
        try:
            g = e2_grade.grade_final(items[rec["item_id"]], local.ex, kind, payload, known)
        except Exception as e:
            g = {"pass": None, "fail_type": "grader_error", "detail": f"{type(e).__name__}: {e}"[:300]}
        return {**rec, "final_kind": kind, **g}

    with cf.ThreadPoolExecutor(args.workers) as pool:
        out = list(pool.map(regrade, recs))
    (dst / "calls.jsonl").write_text("".join(json.dumps(r, default=str) + "\n" for r in out))

    manifest = json.loads((src / "manifest.json").read_text())
    grader_sha = hashlib.sha256((SCRIPTS / "e1_grade.py").read_bytes() + (SCRIPTS / "e2_grade.py").read_bytes()).hexdigest()[:12]
    manifest.update(run=dst.name, regraded_from=args.run, grader_sha=grader_sha,
                    regraded=dt.datetime.now().isoformat(timespec="seconds"), sandbox_fingerprint_regrade=fp)
    (dst / "manifest.json").write_text(json.dumps(manifest, indent=1))

    before, after = sum(old_pass), sum(bool(r.get("pass")) for r in out)
    changed = sum(o != bool(r.get("pass")) for o, r in zip(old_pass, out))
    print(f"{dst.name}: pass {before} -> {after} ({changed} items changed verdict)")


if __name__ == "__main__":
    main()
