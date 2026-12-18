#!/usr/bin/env python3
"""Re-grade a finished E1 run with the current grader, without calling any model.

Reads docs/experiments/runs/<run>/calls.jsonl, grades every stored reply again on the
sandbox, and writes docs/experiments/runs/<run>_regraded/ (calls.jsonl + manifest.json).
Use after a grader fix; the model replies, tokens, cost and latency are kept as they were.

Usage:
    python docs/experiments/scripts/regrade_e1.py --run e1_claude_val
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import threading

import db
import e1_grade
from common import RUNS, SCRIPTS, load_items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", default=None, help="output run name (default: <run>_regraded)")
    args = ap.parse_args()
    src = RUNS / args.run
    dst = RUNS / (args.out or f"{args.run}_regraded")
    dst.mkdir(exist_ok=True)
    items = load_items()
    recs = [json.loads(l) for l in (src / "calls.jsonl").read_text().splitlines()]
    old_pass = [bool(r.get("pass")) for r in recs]

    probe = db.Executor()
    known = set(probe.pks)
    fp = db.fingerprint(probe.conn)
    probe.close()
    local = threading.local()

    def regrade(rec):
        if rec.get("status") != "graded":
            return rec
        if not hasattr(local, "ex"):
            local.ex = db.Executor()
        rec = {k: v for k, v in rec.items()
               if k not in ("pass", "fail_type", "detail", "sql", "reply_kind", "grading", "n_rows")}
        try:
            g = e1_grade.grade(items[rec["item_id"]], local.ex, rec["text"], known)
        except Exception as e:
            g = {"pass": None, "fail_type": "grader_error", "detail": f"{type(e).__name__}: {e}"[:300]}
        return {**rec, **g}

    with cf.ThreadPoolExecutor(args.workers) as pool:
        out = list(pool.map(regrade, recs))
    (dst / "calls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))

    manifest = json.loads((src / "manifest.json").read_text())
    grader_sha = hashlib.sha256((SCRIPTS / "e1_grade.py").read_bytes()).hexdigest()[:12]
    manifest.update(run=dst.name, regraded_from=args.run, grader_sha=grader_sha,
                    regraded=dt.datetime.now().isoformat(timespec="seconds"), sandbox_fingerprint_regrade=fp)
    (dst / "manifest.json").write_text(json.dumps(manifest, indent=1))

    before, after = sum(old_pass), sum(bool(r.get("pass")) for r in out)
    changed = sum(o != bool(r.get("pass")) for o, r in zip(old_pass, out))
    print(f"{dst.name}: pass {before} -> {after} ({changed} calls changed verdict)")


if __name__ == "__main__":
    main()
