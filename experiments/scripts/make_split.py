#!/usr/bin/env python3
"""Split the 600 queries into train / val / test (plan §4) and write splits.json — 240 / 120 / 240.

Stratified on category × difficulty, 2:1:2 in every bucket: 40 / 20 / 40 at L1,
24 / 12 / 24 at L2 and 16 / 8 / 16 at L3 (each category has 100 / 60 / 40 items). Items with the same
query text (the matched pairs) are kept in the same split. Within a bucket the rarer
outcomes (denied, filtered) are dealt out first so each split gets its share.

Usage:
    python docs/experiments/scripts/make_split.py            # writes splits.json
    python docs/experiments/scripts/make_split.py --check    # prints the balance only
"""

import argparse
import collections
import json
import random

from common import SPLITS, load_items

SEED = 20261208
# 2:1:2 per bucket. Was 20/10/20 on every bucket of the 450-item set until 2026-12-14,
# and 10/10/30 (1:1:3) before 2026-12-13.
QUOTAS = {"L1": {"train": 40, "val": 20, "test": 40},
          "L2": {"train": 24, "val": 12, "test": 24},
          "L3": {"train": 16, "val": 8, "test": 16}}
SPLIT_NAMES = ("train", "val", "test")
TOTAL = sum(sum(q.values()) for q in QUOTAS.values()) * 3


def norm(text):
    return " ".join(text.split()).lower()


def make(items):
    rng = random.Random(SEED)
    out = {k: [] for k in SPLIT_NAMES}
    share = {k: v / sum(QUOTAS["L1"].values()) for k, v in QUOTAS["L1"].items()}
    # running counts per split of each visibility condition and outcome, set-wide
    seen = {k: collections.Counter() for k in SPLIT_NAMES}
    freq = collections.Counter()
    for it in items.values():
        freq[it["visibility"]] += 1
        freq[it["expected_outcome"]] += 1

    buckets = collections.defaultdict(list)
    for it in items.values():
        buckets[(it["category"], it["difficulty"])].append(it)

    for key in sorted(buckets):
        groups = collections.defaultdict(list)
        for it in buckets[key]:
            groups[norm(it["query"])].append(it)
        groups = list(groups.values())
        rng.shuffle(groups)
        # rarest labels first, so they get spread before the quotas fill up
        groups.sort(key=lambda g: min(freq[l] for i in g
                                      for l in (i["visibility"], i["expected_outcome"])))
        quota = QUOTAS[key[1].upper()]
        left = dict(quota)
        for g in groups:
            labels = [l for i in g for l in (i["visibility"], i["expected_outcome"])]
            open_ = [n for n in left if left[n] >= len(g)] or [max(left, key=left.get)]
            # the split most under-represented for these labels takes the group;
            # ties go to the split with the most room left in this bucket
            name = min(open_, key=lambda n: (sum(seen[n][l] / share[n] for l in labels),
                                             -left[n] / quota[n]))
            out[name].extend(i["id"] for i in g)
            left[name] -= len(g)
            seen[name].update(labels)
    return {k: sorted(v) for k, v in out.items()}


def report(items, splits):
    for name, ids in splits.items():
        oc = collections.Counter(items[i]["expected_outcome"] for i in ids)
        cat = collections.Counter(f'{items[i]["category"]}-{items[i]["difficulty"]}' for i in ids)
        vis = collections.Counter(items[i]["visibility"] for i in ids)
        print(f"{name:5} {len(ids):3}  outcomes {dict(oc)}")
        print(f"       buckets  {dict(sorted(cat.items()))}")
        print(f"       visibility {dict(sorted(vis.items(), key=lambda x: int(x[0][1:])))}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    items = load_items()
    splits = make(items)
    assert sum(map(len, splits.values())) == len(items) == TOTAL, (len(items), TOTAL)
    report(items, splits)
    if not args.check:
        SPLITS.write_text(json.dumps({"seed": SEED, "quota_per_bucket": QUOTAS,
                                      "splits": splits}, indent=1) + "\n")
        print(f"wrote {SPLITS}")


if __name__ == "__main__":
    main()
