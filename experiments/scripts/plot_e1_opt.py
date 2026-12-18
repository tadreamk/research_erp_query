#!/usr/bin/env python3
"""Plot the train and val accuracy curves of the E1 prompt optimisation loop (report/e1.md).

Reads docs/experiments/runs/<run>/history.json and writes figures/<run>_accuracy.png: train
accuracy aₖ and val accuracy bₖ per iteration k, with the frozen prompt v* (best bₖ) marked.

Usage (from the repo root):
    python docs/experiments/scripts/plot_e1_opt.py --run e1_opt
"""

import argparse
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import REPO, RUNS

SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
TRAIN, VAL = "#2a78d6", "#eb6834"   # categorical slots 1 and 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="e1_opt")
    ap.add_argument("--title", default="", help="prefix for the chart title, e.g. \"E2: \"")
    args = ap.parse_args()
    hist = json.loads((RUNS / args.run / "history.json").read_text())
    ks = [h["k"] for h in hist]
    acc = [100 * h["acc"] for h in hist]
    val = [100 * h["val_acc"] for h in hist]
    best = max(hist, key=lambda h: (h["val_acc"], -h["k"]))

    fig, ax = plt.subplots(figsize=(8, 4.4), dpi=200, facecolor=SURFACE)
    ax.set_facecolor(SURFACE)
    for ys, color, name in ((acc, TRAIN, "train aₖ"), (val, VAL, "val bₖ")):
        ax.plot(ks, ys, color=color, linewidth=2, marker="o", markersize=6, label=name,
                markeredgecolor=SURFACE, markeredgewidth=2, zorder=3)
        ax.annotate(name, (ks[-1], ys[-1]), textcoords="offset points", xytext=(10, 0),
                    va="center", fontsize=10, color=INK2)
    ax.axvline(best["k"], color=GRID, linewidth=1.5, zorder=1)
    ax.annotate(f"v* = v{best['k']}: val {100 * best['val_acc']:.1f}%", (best["k"], 100 * best["val_acc"]),
                textcoords="offset points", xytext=(0, 12), ha="center", fontsize=10, color=INK,
                bbox={"boxstyle": "round,pad=0.2", "facecolor": SURFACE, "edgecolor": "none"}, zorder=4)
    ax.legend(loc="upper left", frameon=False, fontsize=9, labelcolor=INK2)
    ax.set_xlim(ks[0] - 0.4, ks[-1] + 0.9)
    both = acc + val
    ax.set_xticks(ks, [f"v{k}" for k in ks])
    lo, hi = min(both), max(both)
    ax.set_ylim(max(0, lo - 10), min(100, hi + 10))
    ax.set_xlabel("Iteration (system prompt version)", color=INK2, fontsize=10)
    ax.set_ylabel("Accuracy (%)", color=INK2, fontsize=10)
    import common
    n_val = len(common.load_split("val"))
    reps = hist[0].get("val_reps", 1)
    val_label = f"{reps} × {n_val} val" if reps > 1 else f"{n_val} val"
    ax.set_title(f"{args.title}Train and val accuracy per iteration (Haiku 5.5, {hist[0]['n']} train + {val_label})",
                 color=INK, fontsize=12, loc="left")
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    fig.tight_layout()
    out = REPO / "figures" / f"{args.run}_accuracy.png"
    fig.savefig(out, facecolor=SURFACE)
    print(f"wrote {out.relative_to(REPO)}")


if __name__ == "__main__":
    main()
