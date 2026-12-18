#!/usr/bin/env python3
"""Numbers for the manuscript (plan/261216_manuscript_plan.md §2.3).

Reads the test runs of every system and the benchmark items, and writes
docs/experiments/writing/markdown/_numbers.md. No model calls; deterministic (bootstrap seed 0).

Systems (one run per configuration, 240 test items):
  baseline        E1  runs/e1_test_vstar_<A>/        single-shot SQL, v8
  baseline_facts  R1  runs/e1f_test_vstar_<A>/       single-shot SQL + caller facts (if present)
  no_retrieval    E2  runs/e2_test_v3_<A>/           SQUIRE without retrieval (full schema), v3
  squire          E3  runs/e3_test_A3_<A>/           SQUIRE (retrieval every turn + lookup), v3

Usage (from the repo root):
    python docs/experiments/scripts/paper_stats.py
"""

import collections
import json
import math
import random
import statistics

import yaml

from common import REPO, RUNS, load_items, load_split

OUT = REPO / "docs" / "experiments" / "writing" / "markdown" / "_numbers.md"
CONFIGS = [("A1", "Haiku", "low"), ("A2", "Haiku", "medium"), ("A4", "Haiku", "high"),
           ("A3", "Sonnet", "low"), ("A5", "Sonnet", "medium"), ("A7", "Sonnet", "high"),
           ("A6", "Opus", "low"), ("A8", "Opus", "medium"), ("A9", "Opus", "high")]
SYSTEMS = [("baseline", "Single-shot baseline", "e1_test_vstar_{}"),
           ("baseline_facts", "Single-shot baseline + caller facts", "e1f_test_vstar_{}"),
           ("no_retrieval", "SQUIRE without retrieval", "e2_test_v3_{}"),
           ("squire", "SQUIRE", "e3_test_A3_{}")]
FAIL_LABELS = {"wrong_rows": "Wrong rows", "wrong_write": "Wrong write", "missed_denial": "Missed refusal",
               "wrong_denial": "Over-refusal", "exec_error": "SQL error", "parse_error": "Format error",
               "wrong_form": "Format error", "no_final_answer": "No final answer", "rejected": "Format error"}
B = 2000


def load(run):
    path = RUNS / run / "calls.jsonl"
    if not path.exists():
        return None
    recs = {}
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if r.get("status") == "graded":
            recs[r["item_id"]] = r
    return recs


PRICES = {a: (c["price_in"] / 1e6, c["price_out"] / 1e6) for a, c in
          yaml.safe_load((REPO / "docs/experiments/scripts/configs/models.yaml").read_text())["claude_cli"].items()}


def cost_nocache(r, a):
    """Cost of one request without prompt caching: every input token (cached, written or plain) at the
    full input price, plus output tokens (reasoning included) at the output price, summed over all turns."""
    pin, pout = PRICES[a]
    return (r.get("input_tokens") or 0) * pin + (r.get("output_tokens") or 0) * pout


def pct(x):
    return f"{100 * x:.1f}"


def acc(recs, ids):
    return sum(bool(recs[i]["pass"]) for i in ids) / len(ids) if ids else float("nan")


def boot_ci(values, seed=0):
    rnd = random.Random(seed)
    n = len(values)
    means = sorted(sum(rnd.choice(values) for _ in range(n)) / n for _ in range(B))
    return means[int(0.025 * B)], means[int(0.975 * B) - 1]


def mcnemar_exact(b, c):
    """Two-sided exact McNemar p on the discordant counts b, c."""
    n, k = b + c, min(b, c)
    if n == 0:
        return 1.0
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def fmt_p(p):
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def latency(r):
    """Model API time of all turns plus SQL time (e2.md §5); E1 has one call."""
    return (r.get("api_latency_s") or r.get("latency_s") or 0) + (r.get("sql_time_s") or 0)


def quantile(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def main():
    items = load_items()
    test = load_split("test")
    data = {}
    for key, _, pattern in SYSTEMS:
        runs = {a: load(pattern.format(a)) for a, _, _ in CONFIGS}
        runs = {a: r for a, r in runs.items() if r and len(r) == len(test)}
        if runs:
            data[key] = runs
    names = {k: n for k, n, _ in SYSTEMS}
    cfg_name = {a: f"{m} {e}" for a, m, e in CONFIGS}
    L = ["# Numbers for the manuscript", "",
         "*Written by `docs/experiments/scripts/paper_stats.py` — do not edit by hand. Test split, "
         "240 items, one run per configuration; 95% CIs are bootstrap over items (2,000 resamples, seed 0).*", "",
         "Systems present: " + ", ".join(f"{names[k]} ({len(v)} configurations)" for k, v in data.items()), ""]

    # 1. Accuracy per system and configuration
    L += ["## 1. Accuracy by system and configuration", "",
          "| Configuration | " + " | ".join(names[k] for k in data) + " |",
          "|---|" + "---:|" * len(data)]
    for a, _, _ in CONFIGS:
        cells = []
        for k in data:
            if a in data[k]:
                v = [int(bool(data[k][a][i]["pass"])) for i in test]
                lo, hi = boot_ci(v)
                cells.append(f"{pct(sum(v) / len(v))} ({pct(lo)}–{pct(hi)})")
            else:
                cells.append("—")
        L.append(f"| {cfg_name[a]} | " + " | ".join(cells) + " |")
    L.append("")
    for k in data:
        accs = [acc(data[k][a], test) for a in data[k]]
        L.append(f"- {names[k]}: range {pct(min(accs))}–{pct(max(accs))}%, mean {pct(statistics.mean(accs))}%")
    L.append("")

    # 2. Paired comparisons
    pairs = [("squire", "baseline"), ("no_retrieval", "baseline"), ("squire", "no_retrieval"),
             ("baseline_facts", "baseline"), ("squire", "baseline_facts"), ("no_retrieval", "baseline_facts")]
    for x, y in pairs:
        if x not in data or y not in data:
            continue
        L += [f"## 2. Paired: {names[x]} − {names[y]}", "",
              "| Configuration | " + f"{names[y]} | {names[x]} | Δ (95% CI) | Only {names[x]} / only {names[y]} | McNemar p | "
              "Δ denied | Δ not denied (allowed + filtered) | Δ L1 / L2 / L3 | Δ GET / PUT / POST |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|---|"]
        deltas = []
        for a, _, _ in CONFIGS:
            if a not in data[x] or a not in data[y]:
                continue
            X, Y = data[x][a], data[y][a]
            d = [int(bool(X[i]["pass"])) - int(bool(Y[i]["pass"])) for i in test]
            lo, hi = boot_ci(d)
            b, c = d.count(1), d.count(-1)
            den = [i for i in test if items[i]["expected_outcome"] == "denied"]
            nd = [i for i in test if items[i]["expected_outcome"] != "denied"]
            by = lambda f, vals: " / ".join(f"{100 * (acc(X, s) - acc(Y, s)):+.1f}" for s in
                                            ([i for i in test if items[i][f] == v] for v in vals))
            deltas.append(sum(d) / len(d))
            L.append(f"| {cfg_name[a]} | {pct(acc(Y, test))} | {pct(acc(X, test))} | {100 * sum(d) / len(d):+.1f} "
                     f"({100 * lo:+.1f} to {100 * hi:+.1f}) | {b} / {c} | {fmt_p(mcnemar_exact(b, c))} | "
                     f"{100 * (acc(X, den) - acc(Y, den)):+.1f} ({pct(acc(Y, den))} → {pct(acc(X, den))}) | "
                     f"{100 * (acc(X, nd) - acc(Y, nd)):+.1f} ({pct(acc(Y, nd))} → {pct(acc(X, nd))}) | "
                     f"{by('difficulty', ['L1', 'L2', 'L3'])} | {by('category', ['GET', 'PUT', 'POST'])} |")
        L += ["", f"Δ range {100 * min(deltas):+.1f} to {100 * max(deltas):+.1f} points.", ""]

    # 3. Breakdown by category / level / outcome per system
    L += ["## 3. Accuracy by category, level and outcome", ""]
    for k in data:
        L += [f"### {names[k]}", "", "| Configuration | GET | PUT | POST | L1 | L2 | L3 | Allowed | Denied | Filtered |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for a, _, _ in CONFIGS:
            if a not in data[k]:
                continue
            R = data[k][a]
            cells = [pct(acc(R, [i for i in test if items[i][f] == v])) for f, v in
                     [("category", "GET"), ("category", "PUT"), ("category", "POST"), ("difficulty", "L1"),
                      ("difficulty", "L2"), ("difficulty", "L3"), ("expected_outcome", "allowed"),
                      ("expected_outcome", "denied"), ("expected_outcome", "filtered")]]
            L.append(f"| {cfg_name[a]} | " + " | ".join(cells) + " |")
        L.append("")

    # 4. Visibility condition, pooled over the configurations of each system
    vis = [f"V{n}" for n in range(1, 11)]
    count = collections.Counter(items[i]["visibility"] for i in test)
    L += ["## 4. Accuracy by visibility condition (pooled over configurations)", "",
          "| Condition | Test items | Denied items | " + " | ".join(names[k] for k in data) + " |",
          "|---|---:|---:|" + "---:|" * len(data)]
    for v in vis:
        ids = [i for i in test if items[i]["visibility"] == v]
        nden = sum(items[i]["expected_outcome"] == "denied" for i in ids)
        cells = [pct(statistics.mean(acc(data[k][a], ids) for a in data[k])) for k in data]
        L.append(f"| {v} | {len(ids)} | {nden} | " + " | ".join(cells) + " |")
    L.append("")

    # 5. Failure types
    L += ["## 5. Failure types (summed over configurations)", ""]
    labels = sorted(set(FAIL_LABELS.values()))
    L += ["| System | Runs | Failures | " + " | ".join(labels) + " |", "|---|---:|---:|" + "---:|" * len(labels)]
    for k in data:
        c = collections.Counter()
        n = 0
        for a in data[k]:
            for i in test:
                r = data[k][a][i]
                n += 1
                if not r["pass"]:
                    c[FAIL_LABELS.get(r.get("fail_type"), str(r.get("fail_type")))] += 1
        L.append(f"| {names[k]} | {n} | {sum(c.values())} | " + " | ".join(str(c[l]) for l in labels) + " |")
    L.append("")

    # 6. Cost, latency, turns, tokens
    L += ["## 6. Cost, latency and effort", "",
          "| System | Configuration | USD / request | USD / 1,000 requests | USD / correct answer | Median latency s | p90 latency s | "
          "Mean turns | Input tokens | Output + reasoning tokens |",
          "|---|---|---:|---:|---:|---:|---:|---:|---|---:|"]
    for k in data:
        for a, _, _ in CONFIGS:
            if a not in data[k]:
                continue
            rs = [data[k][a][i] for i in test]
            cost = sum(cost_nocache(r, a) for r in rs)
            npass = sum(bool(r["pass"]) for r in rs)
            lat = [latency(r) for r in rs]
            turns = statistics.mean(r.get("n_turns", 1) for r in rs)
            inp = statistics.mean(r.get("input_tokens") or 0 for r in rs)
            out = statistics.mean(r.get("output_tokens") or 0 for r in rs)
            L.append(f"| {names[k]} | {cfg_name[a]} | {cost / len(rs):.4f} | {1000 * cost / len(rs):.2f} | "
                     f"{cost / npass:.4f} | {statistics.median(lat):.1f} | {quantile(lat, 0.9):.1f} | {turns:.2f} | "
                     f"{inp:,.0f} | {out:,.0f} |")
    L += ["", "*Latency is model API time summed over turns plus SQL time, for every system. `e1.md` §6 "
          "reported wall-clock time for the baseline (it includes the `claude -p` start-up), so its medians "
          "are 1–1.5 s higher than here.*",
          "", "*Cost assumes no prompt caching: all input tokens at the list input price and all output "
          "tokens (reasoning included) at the list output price, summed over turns. Output tokens include "
          "reasoning tokens.*", ""]

    # 7. SQUIRE retrieval diagnostics
    if "squire" in data:
        L += ["## 7. SQUIRE retrieval diagnostics", "",
              "| Configuration | Gold tables all given | Accuracy when all given | Accuracy when not | Items not covered | "
              "Tables given (mean) | Lookups per item |", "|---|---:|---:|---:|---:|---:|---:|"]
        for a, _, _ in CONFIGS:
            if a not in data["squire"]:
                continue
            R = data["squire"][a]
            cov = [i for i in test if R[i].get("gold_covered")]
            unc = [i for i in test if not R[i].get("gold_covered")]
            tg = statistics.mean(len(R[i].get("tables_given") or []) for i in test)
            lk = statistics.mean(R[i].get("n_lookups") or 0 for i in test)
            L.append(f"| {cfg_name[a]} | {pct(len(cov) / len(test))} | {pct(acc(R, cov))} | "
                     f"{pct(acc(R, unc)) if unc else '—'} | {len(unc)} | {tg:.1f} | {lk:.2f} |")
        L.append("")

    # 8. Matched pairs
    by_text = collections.defaultdict(list)
    for i in test:
        by_text[" ".join(items[i]["query"].split()).lower()].append(i)
    mpairs = [v for v in by_text.values() if len(v) >= 2
              and len({items[i]["acting_user"] for i in v}) > 1 and len({items[i]["expected_outcome"] for i in v}) > 1]
    L += ["## 8. Matched pairs in test (same text, different caller, different outcome)", "",
          f"{len(mpairs)} pairs ({sum(map(len, mpairs))} items). A pair passes only if every item passes.", "",
          "| System | Pair accuracy, mean over configurations | Range |", "|---|---:|---|"]
    for k in data:
        vals = [sum(all(data[k][a][i]["pass"] for i in p) for p in mpairs) / len(mpairs) for a in data[k]]
        L.append(f"| {names[k]} | {pct(statistics.mean(vals))} | {pct(min(vals))}–{pct(max(vals))} |")
    L.append("")

    # 9. Benchmark statistics
    all_ids = list(items)
    L += ["## 9. Benchmark statistics (all 600 items)", "",
          "| Category | L1 | L2 | L3 | Allowed | Denied | Filtered |", "|---|---:|---:|---:|---:|---:|---:|"]
    for cat in ["GET", "PUT", "POST"]:
        ids = [i for i in all_ids if items[i]["category"] == cat]
        cc = collections.Counter(items[i]["difficulty"] for i in ids)
        oc = collections.Counter(items[i]["expected_outcome"] for i in ids)
        L.append(f"| {cat} | {cc['L1']} | {cc['L2']} | {cc['L3']} | {oc['allowed']} | {oc['denied']} | {oc['filtered']} |")
    oc = collections.Counter(items[i]["expected_outcome"] for i in all_ids)
    L.append(f"| **Total** | 300 | 180 | 120 | {oc['allowed']} | {oc['denied']} | {oc['filtered']} |")
    vc = collections.Counter(items[i]["visibility"] for i in all_ids)
    vden = collections.Counter(items[i]["visibility"] for i in all_ids if items[i]["expected_outcome"] == "denied")
    L += ["", "| Condition | Items | Denied | In test |", "|---|---:|---:|---:|"]
    for v in vis:
        L.append(f"| {v} | {vc[v]} | {vden[v]} | {count[v]} |")
    ntab = [len(items[i]["tables"]) for i in all_ids]
    feats = collections.Counter(items[i]["feature"] for i in all_ids)
    tabs = collections.Counter(t for i in all_ids for t in items[i]["tables"])
    users = collections.Counter(items[i]["acting_user"] for i in all_ids)
    L += ["", f"- Tables per item: mean {statistics.mean(ntab):.2f}, max {max(ntab)}; "
              f"by level: " + ", ".join(f"{lv} {statistics.mean(len(items[i]['tables']) for i in all_ids if items[i]['difficulty'] == lv):.2f}"
                                       for lv in ["L1", "L2", "L3"]),
          f"- Distinct tables referenced: {len(tabs)}; most used: " + ", ".join(f"{t} ({n})" for t, n in tabs.most_common(5)),
          f"- Features: {len(feats)}; largest: " + ", ".join(f"{f} ({n})" for f, n in feats.most_common(5)),
          f"- Callers: " + ", ".join(f"{u} ({n})" for u, n in users.most_common()),
          f"- Request length: mean {statistics.mean(len(items[i]['query'].split()) for i in all_ids):.1f} words", ""]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(L) + "\n")
    print(f"wrote {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
