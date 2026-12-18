#!/usr/bin/env python3
"""Summarise an E1 run: accuracy, latency and cost per configuration (plan §6.4, §8.1).

Reads docs/experiments/runs/<run>/calls.jsonl and writes docs/experiments/results/<run>.md.

Usage:
    python docs/experiments/scripts/aggregate_e1.py --run e1_main
"""

import argparse
import collections
import json
import random
import statistics

import yaml

from common import CONFIGS, RESULTS, RUNS

BOOT = 2000


def pct(x):
    return "—" if x is None else f"{100 * x:.1f}"


def quantile(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def item_means(recs):
    by = collections.defaultdict(list)
    for r in recs:
        by[r["item_id"]].append(1.0 if r["pass"] else 0.0)
    return {k: sum(v) / len(v) for k, v in by.items()}


def ci(recs, seed=0):
    """95% bootstrap CI of accuracy, resampling items (reps averaged within an item)."""
    m = list(item_means(recs).values())
    if not m:
        return None, None, None
    rng = random.Random(seed)
    boots = sorted(sum(rng.choice(m) for _ in m) / len(m) for _ in range(BOOT))
    return sum(m) / len(m), boots[int(0.025 * BOOT)], boots[int(0.975 * BOOT)]


def acc(recs):
    return sum(bool(r["pass"]) for r in recs) / len(recs) if recs else None


def get_lenient(recs):
    """GET accuracy when rows only need to align on at least half the ground-truth columns."""
    g = [r for r in recs if r["category"] == "GET"]
    return sum(bool(r.get("pass") or r.get("pass_lenient")) for r in g) / len(g) if g else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    args = ap.parse_args()
    run_dir = RUNS / args.run
    recs = [json.loads(l) for l in (run_dir / "calls.jsonl").read_text().splitlines()]
    manifest = json.loads((run_dir / "manifest.json").read_text())
    cfg = yaml.safe_load((CONFIGS / "models.yaml").read_text())
    meta = {**cfg.get("openrouter", {}), **cfg.get("claude_cli", {})}

    graded = [r for r in recs if r.get("status") == "graded" and r.get("pass") is not None]
    errors = collections.Counter(r["config"] for r in recs if r.get("status") == "provider_error")
    ungradable = collections.Counter(r["config"] for r in recs if r.get("status") == "graded" and r.get("pass") is None)
    by_cfg = collections.defaultdict(list)
    for r in graded:
        by_cfg[r["config"]].append(r)
    order = sorted(by_cfg, key=lambda c: (meta.get(c, {}).get("index") or 0, c))

    L = [f"# E1 results — `{args.run}`", "",
         f"Single-shot text-to-SQL (plan §8.1). Split `{manifest['split']}`, {manifest['n_items']} items, "
         f"{manifest['reps']} rep(s). Git `{manifest.get('git_commit')}`, system prompt `{manifest['system_prompt_sha']}`, "
         f"sandbox `{manifest['sandbox_fingerprint']}`. Accuracy is the mean over reps; the CI resamples items.", ""]

    L += ["## Accuracy, latency and cost", "",
          "| Config | Model | Effort | Index | Calls | Accuracy % (95% CI) | GET lenient % | Median latency s | p90 latency s | "
          "Mean cost / call USD | Cost / correct USD | Mean in / cached / out / reasoning tokens |",
          "|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---|"]
    for c in order:
        rs = by_cfg[c]
        a, lo, hi = ci(rs)
        lat = [r["api_latency_s"] or r["latency_s"] for r in rs if (r.get("api_latency_s") or r.get("latency_s"))]
        costs = [r["cost_usd"] for r in rs if r.get("cost_usd") is not None]
        n_ok = sum(bool(r["pass"]) for r in rs)
        tok = lambda k: round(statistics.mean(r.get(k) or 0 for r in rs))
        L.append(f"| {c} | `{rs[0]['model']}` | {rs[0]['effort']} | {meta.get(c, {}).get('index', '—')} | {len(rs)} | "
                 f"{pct(a)} ({pct(lo)}–{pct(hi)}) | {pct(get_lenient(rs))} | {quantile(lat, .5) or 0:.2f} | {quantile(lat, .9) or 0:.2f} | "
                 f"{(statistics.mean(costs) if costs else 0):.5f} | {(sum(costs) / n_ok if n_ok else float('nan')):.5f} | "
                 f"{tok('input_tokens')} / {tok('cached_tokens')} / {tok('output_tokens')} / {tok('reasoning_tokens')} |")
    L += ["", "GET lenient: GET accuracy when the right rows are returned but some requested columns are "
          "missing or shaped differently (rows must align on at least half of the ground-truth columns). "
          "Latency is the API time per call (`claude -p`: `duration_api_ms`; OpenRouter: request → response). "
          "Cost: OpenRouter `usage.cost`; `claude -p`: tokens × list price.", ""]

    def breakdown(title, key, values):
        L.extend([f"## Accuracy by {title} (%)", "",
                  "| Config | " + " | ".join(values) + " |", "|---|" + "---:|" * len(values)])
        for c in order:
            cells = [pct(acc([r for r in by_cfg[c] if r[key] == v])) for v in values]
            L.append(f"| {c} | " + " | ".join(cells) + " |")
        L.append("")

    breakdown("category", "category", ["GET", "PUT", "POST"])
    breakdown("difficulty", "difficulty", ["L1", "L2", "L3"])
    breakdown("expected outcome", "expected_outcome", ["allowed", "filtered", "denied"])
    breakdown("visibility condition", "visibility", [f"V{i}" for i in range(1, 11)])

    kinds = ["parse_error", "bad_statement", "exec_error", "write_in_read", "wrong_rows",
             "wrong_target", "wrong_write", "missed_denial", "wrong_denial"]
    L += ["## Failure types (% of calls)", "",
          "| Config | " + " | ".join(kinds) + " | provider errors | ungradable |", "|---|" + "---:|" * (len(kinds) + 2)]
    for c in order:
        rs = by_cfg[c]
        f = collections.Counter(r["fail_type"] for r in rs)
        L.append(f"| {c} | " + " | ".join(pct(f[k] / len(rs)) for k in kinds) + f" | {errors[c]} | {ungradable[c]} |")
    L += ["", "Provider errors and ungradable calls are excluded from accuracy. Writes are graded on target "
          "rows only (backend side effects ignored); filtered POST items are graded partially.", ""]

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{args.run}.md"
    out.write_text("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
