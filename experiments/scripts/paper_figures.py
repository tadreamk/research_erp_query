#!/usr/bin/env python3
"""Data figures for the manuscript (plan/261216_manuscript_plan.md §3.2).

  figures/paper_fig_prompt_optimisation.png   train / val accuracy per prompt version, two panels
  figures/paper_fig_cost_accuracy.png         USD per request (log) vs. test accuracy, 3 systems × 9 configurations

Static, print-ready (300 dpi, white background, readable in greyscale: every series has its own
marker shape and a direct label). Palette: categorical slots 1–3 of the dataviz reference palette (blue, orange, aqua),
validated with validate_palette.js (light mode, all checks pass).

Usage (from the repo root):
    python docs/experiments/scripts/paper_figures.py
"""

import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from common import REPO, RUNS, load_split
from paper_stats import CONFIGS, cost_nocache, load

FIG = REPO / "figures"
BLUE, ORANGE, AQUA, VIOLET = "#2a78d6", "#eb6834", "#1baf7a", "#4a3aa7"
INK, MUTED, GRID = "#1f1f1e", "#5f5e58", "#e4e3dd"
# Reasoning effort in Figure 4: green / blue / red. Green is lightened and red darkened so the two stay
# apart for deuteranopes; validate_palette.js --pairs all passes every check (light mode).
EFFORT_LOW, EFFORT_MED, EFFORT_HIGH = "#4cb860", "#2a78d6", "#b5252b"

plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
                     "font.size": 9, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED,
                     "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True})


def graded_acc(run):
    recs = [json.loads(l) for l in (RUNS / run / "calls.jsonl").read_text().splitlines()]
    recs = [r for r in recs if r.get("status") == "graded"]
    return 100 * sum(bool(r["pass"]) for r in recs) / len(recs)


def rescored_val(k):
    """SQUIRE prompts re-scored on the audited val items (e2.md §9); v5's re-score is the §10 run."""
    return graded_acc("e2_v5_val_haiku_low" if k == 5 else f"e2_rescore_v{k}_val")


def prompt_optimisation():
    panels = [("(a) Single-shot baseline", "e1_opt", 8), ("(b) SQUIRE (prompt tuned with the full schema)", "e2_opt", 3)]
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.6), sharey=True)
    for ax, (title, run, chosen) in zip(axes, panels):
        h = json.loads((RUNS / run / "history.json").read_text())
        k = [x["k"] for x in h]
        train = [100 * x["acc"] for x in h]
        val = [rescored_val(x["k"]) if run == "e2_opt" else 100 * x["val_acc"] for x in h]
        ax.plot(k, train, color=BLUE, lw=2, marker="o", ms=5, mec="white", mew=1)
        ax.plot(k, val, color=ORANGE, lw=2, marker="s", ms=5, mec="white", mew=1)
        i = k.index(chosen)
        ax.plot([chosen], [val[i]], marker="o", ms=12, mfc="none", mec=INK, mew=1.2)
        ax.annotate(f"selected v{chosen}", (chosen, val[i]), xytext=(0, 11 if run == "e1_opt" else -19), textcoords="offset points",
                    ha="center", fontsize=8, color=INK)
        ax.text(k[-1] + 0.25, train[-1], "train", color=INK, va="center", fontsize=8)
        ax.text(k[-1] + 0.25, val[-1], "val", color=INK, va="center", fontsize=8)
        ax.set_title(title, fontsize=9, loc="left", color=INK)
        ax.set_xlabel("Prompt version")
        ax.set_xticks(k)
        ax.set_xlim(0.5, k[-1] + 1.3)
    axes[0].set_ylabel("Accuracy (%)")
    axes[0].set_ylim(60, 101)
    fig.tight_layout()
    out = FIG / "paper_fig_prompt_optimisation.png"
    fig.savefig(out, dpi=300, facecolor="white")
    print(f"wrote {out.relative_to(REPO)}")


def squire_training():
    """SQUIRE prompt-optimisation curves for the paper (data of figures/e2_opt_accuracy.png, run
    `e2_opt`): training accuracy, and the latest validation accuracy, i.e. each version re-scored on
    the audited validation items. The selected prompt (v3; tie with v5, earliest kept) is ringed."""
    h = json.loads((RUNS / "e2_opt" / "history.json").read_text())
    k = [x["k"] for x in h]
    train = [100 * x["acc"] for x in h]
    val = [rescored_val(x) for x in k]
    fig, ax = plt.subplots(figsize=(6.6, 2.8))
    ax.plot(k, train, color=BLUE, lw=2, marker="o", ms=5, mec="white", mew=1)
    ax.plot(k, val, color=ORANGE, lw=2, marker="s", ms=5, mec="white", mew=1)
    ax.text(k[-1] + 0.15, train[-1], "training", color=INK, va="center", fontsize=8)
    ax.text(k[-1] + 0.15, val[-1], "validation", color=INK, va="center", fontsize=8)
    i3 = k.index(3)
    ax.plot([3], [val[i3]], marker="o", ms=12, mfc="none", mec=INK, mew=1.2)
    ax.annotate("selected: v3", (3, val[i3]), xytext=(0, -18), textcoords="offset points", ha="center", fontsize=8, color=INK)
    ax.set_xticks(k)
    ax.set_xticklabels([f"v{x}" for x in k])
    ax.set_xlabel("System prompt version")
    ax.set_ylabel("Accuracy (%)")
    ax.set_ylim(86, 101)
    ax.set_xlim(0.6, k[-1] + 1.3)
    fig.tight_layout()
    out = FIG / "paper_fig_squire_training.png"
    fig.savefig(out, dpi=300, facecolor="white")
    print(f"wrote {out.relative_to(REPO)}")


def cost_accuracy():
    """Cost (without prompt caching) against test accuracy. Shape encodes the model, colour the reasoning effort (green /
    blue / red) and fill the system: hollow = single-shot baseline, half-filled =
    SQUIRE without retrieval, filled = SQUIRE."""
    from matplotlib.lines import Line2D
    test = load_split("test")
    systems = [("Single-shot baseline", "e1_test_vstar_{}", "none"),
               ("SQUIRE without retrieval", "e2_test_v3_{}", "bottom"),
               ("SQUIRE", "e3_test_A3_{}", "full")]
    marker = {"Haiku": "o", "Sonnet": "s", "Opus": "*"}
    size = {"Haiku": 7.5, "Sonnet": 7, "Opus": 11.5}
    colour = {"low": EFFORT_LOW, "medium": EFFORT_MED, "high": EFFORT_HIGH}
    fig, ax = plt.subplots(figsize=(6.6, 3.3))
    points = []
    for name, pattern, fill in systems:
        for a, model, effort in CONFIGS:
            recs = load(pattern.format(a))
            x = sum(cost_nocache(recs[i], a) for i in test) / len(test)
            y = 100 * sum(bool(recs[i]["pass"]) for i in test) / len(test)
            points.append((x, y, name, model, effort))
            c = colour[effort]
            ax.plot([x], [y], ls="none", marker=marker[model], ms=size[model], fillstyle=fill,
                    mfc=c if fill != "none" else "white", mfcalt="white", mec=c, mew=1.4, zorder=3)
    # Pareto frontier over all 27 points: cheaper and at least as accurate
    front, best = [], -1
    for x, y, *_ in sorted(points):
        if y > best:
            front.append((x, y))
            best = y
    ax.plot([p[0] for p in front], [p[1] for p in front], color=MUTED, lw=1, ls="--", zorder=2)
    ax.text(0.012, 96.7, "Pareto frontier", fontsize=8, color=MUTED, ha="left")
    ax.set_xscale("log")
    ticks = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{x:g}" for x in ticks])
    ax.minorticks_off()
    ax.set_xlim(0.0033, 0.33)
    ax.set_xlabel("Cost per request (USD, log scale)")
    ax.set_ylabel("Test accuracy (%)")
    ax.set_ylim(72, 99)
    h = lambda m, c, f, ms=6.5: Line2D([], [], ls="none", marker=m, ms=ms, fillstyle=f, mfc=c if f != "none" else "white",
                                        mfcalt="white", mec=c, mew=1.4)
    groups = [("Model", [(h(marker[m], MUTED, "full", {"Haiku": 6.5, "Sonnet": 6, "Opus": 9}[m]), m) for m in marker]),
              ("Reasoning effort", [(h("o", colour[e], "full"), e) for e in colour]),
              ("System", [(h("o", MUTED, f), n) for n, _, f in systems])]
    for k, (title, items) in enumerate(groups):
        leg = fig.legend([a for a, _ in items], [b for _, b in items], title=title, loc="lower left",
                         bbox_to_anchor=(0.10 + 0.27 * k + (0.03 if k == 2 else 0), 0.0), frameon=False,
                         fontsize=7.5, title_fontsize=8, ncol=1, labelspacing=0.3, borderaxespad=0.2, handletextpad=0.3, alignment="left")
    fig.tight_layout(rect=(0, 0.2, 1, 1))
    out = FIG / "paper_fig_cost_accuracy.png"
    fig.savefig(out, dpi=300, facecolor="white")
    print(f"wrote {out.relative_to(REPO)}")


if __name__ == "__main__":
    prompt_optimisation()
    squire_training()
    cost_accuracy()
