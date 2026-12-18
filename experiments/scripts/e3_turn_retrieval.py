#!/usr/bin/env python3
"""E3.0b — retrieval at every turn, replayed on saved E2 trajectories (report/e3.md §2.5, §4.1).

At turn t the retrieval query is the request plus what the agent has done so far: the SQL of
each earlier turn and the start of its result. The tables retrieved at each turn are added to
those already given (a union), so the agent's schema grows as it learns. This replays the E2 v3
trajectories (full-schema agent, Haiku low), so it is an upper bound: that agent already knew
every table name, and an E3 agent would only have written SQL on the tables it was shown.

Compared with retrieving once from the request: full coverage of the gold tables after the
whole trajectory, per pool, retriever and k.

Usage (from the repo root; needs EMB_API_KEY and runs/e3_index from e3_retrieval.py):
    python docs/experiments/scripts/e3_turn_retrieval.py
"""

import collections
import json
import re

import numpy as np

from common import RUNS, load_items, load_split
from e3_retrieval import BM25, column_docs, embed, minmax, pools, rrf

TRAJ = {"train": RUNS / "e2_opt_v3" / "calls.jsonl", "val": RUNS / "e2_rescore_v3_val" / "calls.jsonl"}
OBS_CHARS = 300
KS = (3, 5)


def turn_queries(request, turns):
    """Retrieval query before each turn: the request, then each earlier turn's SQL and result."""
    out, so_far = [request], []
    for t in turns[:-1]:
        sql = re.findall(r"```(?:sql|answer)\n(.*?)```", t["reply"], re.S)
        so_far.append(f"Query: {' '.join((sql[-1] if sql else '').split())}\n"
                      f"Result: {' '.join(str(t.get('observation') or '').split())[:OBS_CHARS]}")
        out.append(request + "\n\nSo far:\n" + "\n".join(so_far))
    return out


def main():
    items = load_items()
    trajs = []
    for split, path in TRAJ.items():
        seen = set()
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r.get("status") == "graded" and r["item_id"] in items and r["item_id"] in load_split(split):
                key = (r["item_id"], r.get("rep"))
                if key not in seen:
                    seen.add(key)
                    trajs.append((split, r))
    queries = [turn_queries(items[r["item_id"]]["query"], r["turns"]) for _, r in trajs]
    flat = [q for qs in queries for q in qs]
    q_vec = embed(flat, "query")
    pos, offsets = 0, []
    for qs in queries:
        offsets.append((pos, pos + len(qs)))
        pos += len(qs)

    summary = {}
    for pool_name, docs in pools().items():
        if pool_name == "P1":
            continue
        names = list(docs)
        d1 = embed([docs[n] for n in names], "document")
        owner, cols = [], []
        for j, n in enumerate(names):
            for c in column_docs(n, docs[n]):
                owner.append(j)
                cols.append(c)
        d2, owner = embed(cols, "document"), np.array(owner)
        bm25 = BM25([docs[n] for n in names])
        res = collections.defaultdict(lambda: collections.defaultdict(list))
        for (split, r), qs, (a, b) in zip(trajs, queries, offsets):
            gold = set(items[r["item_id"]]["tables"])
            for retr in ("w0.7_D1", "rrf_D2"):
                for k in KS:
                    union = set()
                    for qi, qtext in zip(range(a, b), qs):
                        if retr == "w0.7_D1":
                            s = 0.7 * minmax(d1 @ q_vec[qi]) + 0.3 * minmax(bm25.scores(qtext))
                        else:
                            sem2 = np.full(len(names), -1.0)
                            np.maximum.at(sem2, owner, d2 @ q_vec[qi])
                            s = rrf(sem2, bm25.scores(qtext))
                        top = {names[j] for j in np.argsort(-s)[:k]}
                        if qi == a:
                            res[(split, retr, k)]["once"].append(gold <= top)
                        union |= top
                    res[(split, retr, k)]["per_turn"].append(gold <= union)
                    res[(split, retr, k)]["sent"].append(len(union))
        summary[pool_name] = {f"{s}|{r}|k={k}": {m: round(100 * float(np.mean(v)), 1) if m != "sent" else round(float(np.mean(v)), 1)
                                                 for m, v in ms.items()} for (s, r, k), ms in res.items()}
    out = RUNS / "e3_retrieval" / "turn_summary.json"
    out.write_text(json.dumps(summary, indent=1))
    for pool_name, rows in summary.items():
        print(f"\n== {pool_name}: full coverage once → per turn (mean tables sent)")
        for key, m in rows.items():
            print(f"  {key:22} {m['once']:5} → {m['per_turn']:5}  ({m['sent']})")


if __name__ == "__main__":
    main()
