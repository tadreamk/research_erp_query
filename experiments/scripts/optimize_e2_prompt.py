#!/usr/bin/env python3
"""Optimise the E2 system prompt: revise on train, stop on val (report/e2.md §3).

The E1 loop (optimize_e1_prompt.py) with the E2 agent: each iteration runs run_e2.py with Haiku
5.5 low on the train items once and the val items --val-reps times; the train results go
back to Opus 5.5 (high) with each failed item's whole trajectory (turns cut to keep the prompt
short). Opus never sees val. Stops when the best val accuracy has not improved for --patience
iterations (or after --max-iters); v* = best val, installed as prompts/e2_system_prompt.md.

Usage (from the repo root):
    python docs/experiments/scripts/optimize_e2_prompt.py --run e2_opt
"""

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys

import yaml

import llm
from common import CONFIGS, PROMPTS, REPO, RUNS, SCRIPTS, load_split
from gen_e1_prompt import EXPERIMENTS, build, check
from run_e1 import sha

HAIKU, OPUS = "A1", "A9"
OPUS_1M = "claude-opus-5-5[1m]"
INSTRUCTION, TEMPLATE, EXTRA = EXPERIMENTS["e2"]
TURN_CHARS = 700        # per reply and per result inside a trajectory
ITEM_CHARS = 4500       # per failed item


def revision_block():
    return re.findall(r"^````text\n(.*?)\n````$", INSTRUCTION.read_text(), re.M | re.S)[1]


def run_split(name, template, split, reps):
    calls = RUNS / name / "calls.jsonl"
    cmd = [sys.executable, str(SCRIPTS / "run_e2.py"), "--configs", HAIKU, "--split", split, "--reps", str(reps),
           "--template", str(template), "--run", name, "--workers", "6", "--max-cost", "10"]
    subprocess.run(cmd, check=True, cwd=REPO, stdout=subprocess.DEVNULL)
    recs = [json.loads(l) for l in calls.read_text().splitlines()]
    recs = [r for r in recs if r.get("status") == "graded"]
    expected = len(load_split(split)) * reps
    if len(recs) != expected:
        sys.exit(f"{name}: {len(recs)} graded items, expected {expected} — re-run to resume")
    return recs


def accuracy(recs):
    return sum(bool(r["pass"]) for r in recs) / len(recs)


def by_level(recs, allowed_only=False):
    """Accuracy per difficulty level (optionally on allowed items only)."""
    out = {}
    for lvl in ("L1", "L2", "L3"):
        sub = [r for r in recs if r["difficulty"] == lvl and (not allowed_only or r["expected_outcome"] == "allowed")]
        out[lvl] = round(accuracy(sub), 4) if sub else None
    return out


def cut(text, n):
    text = (text or "").strip()
    return text if len(text) <= n else text[:n] + " … (cut)"


def trajectory(r):
    parts = []
    for k, t in enumerate(r["turns"], 1):
        parts.append(f"turn {k} reply: {cut(t['reply'], TURN_CHARS)}")
        if t.get("observation"):
            parts.append(f"turn {k} result: {cut(t['observation'], TURN_CHARS)}")
    return cut("\n".join(parts), ITEM_CHARS)


def results_text(recs):
    out = []
    for r in sorted(recs, key=lambda r: r["item_id"]):
        head = f'## {r["item_id"]} — expected {r["expected_outcome"]} — {"PASS" if r["pass"] else "FAIL"}'
        if r["pass"]:
            out.append(head)
        else:
            out.append(f'{head}\nfailure type: {r.get("fail_type")}\ngrader detail: {r.get("detail")}\n'
                       f'trajectory ({r["n_turns"]} turns):\n{trajectory(r)}')
    return "\n\n".join(out)


def revise(out, k, template_text, recs, history):
    base, _ = build(INSTRUCTION)
    hist = ", ".join(f'v{h["k"]} {100 * h["acc"]:.1f}%' for h in history)
    block = (revision_block().replace("{{K}}", str(k)).replace("{{CURRENT_PROMPT}}", template_text.strip())
             .replace("{{HISTORY}}", hist).replace("{{N_TRAIN}}", str(len(recs))).replace("{{ACCURACY}}", f"{100 * accuracy(recs):.1f}%")
             .replace("{{RESULTS}}", results_text(recs)))
    prompt = base + "\n\n" + block
    (out / f"revise_{k}_prompt.txt").write_text(prompt)
    cfg = yaml.safe_load((CONFIGS / "models.yaml").read_text())
    defaults = {**cfg["defaults"], "request_timeout_s": 1800, "claude_max_budget_usd": 10}
    system_file = out / "generator_system.txt"
    system_file.write_text("You are an expert at writing system prompts for LLM agents.\n")
    # 1M-context Opus: with 240 train samples plus failed trajectories, a revision prompt can pass 200k tokens.
    # Cost is still computed at the standard list price.
    opus = {**cfg["claude_cli"][OPUS], "model": OPUS_1M}
    res = llm.call_claude(opus, system_file, prompt, defaults, cfg["anthropic_cache_multipliers"])
    (out / f"revise_{k}.json").write_text(json.dumps(res, indent=1))
    if res["error"]:
        sys.exit(f"revision {k} failed: {res['error']}")
    m = re.search(r"<system_prompt>\s*(.*?)\s*</system_prompt>", res["text"], re.S)
    if not m:
        sys.exit(f"revision {k}: no <system_prompt> block — see revise_{k}.json")
    new = m.group(1).strip() + "\n"
    if problems := check(new, EXTRA):
        sys.exit(f"revision {k}: " + "; ".join(problems))
    return new, res["cost_usd"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="e2_opt")
    ap.add_argument("--first", default=str(RUNS / "e2_prompt_gen_v1" / "e1_system_prompt.md"),
                    help="template v1 (default: the one gen_e1_prompt.py --experiment e2 wrote)")
    ap.add_argument("--max-iters", type=int, default=10)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--val-reps", type=int, default=3)
    args = ap.parse_args()

    out = RUNS / args.run
    out.mkdir(parents=True, exist_ok=True)
    hist_path = out / "history.json"
    history = {h["k"]: h for h in json.loads(hist_path.read_text())} if hist_path.exists() else {}
    if not (out / "v1.md").exists():
        shutil.copy(args.first, out / "v1.md")

    def best():
        return max((h for h in history.values() if "val_acc" in h), key=lambda h: (h["val_acc"], -h["k"]))

    prev_train = None
    for k in range(1, args.max_iters + 1):
        template = out / f"v{k}.md"
        if not template.exists():
            new, opus_usd = revise(out, k - 1, (out / f"v{k - 1}.md").read_text(), prev_train,
                                   [{"k": h["k"], "acc": h["acc"]} for h in sorted(history.values(), key=lambda h: h["k"])])
            history[k - 1]["opus_usd"] = round(opus_usd, 4)
            template.write_text(new)
        train = run_split(f"{args.run}_v{k}", template, "train", 1)
        val = run_split(f"{args.run}_v{k}_val", template, "val", args.val_reps)
        entry = history.get(k, {})
        entry.update({"k": k, "acc": accuracy(train), "n_pass": sum(bool(r["pass"]) for r in train), "n": len(train),
                      "val_acc": accuracy(val), "val_reps": args.val_reps,
                      "val_by_level": by_level(val), "val_allowed_by_level": by_level(val, allowed_only=True),
                      "template_sha": sha(template.read_text()), "words": len(template.read_text().split()),
                      "haiku_usd": round(sum(r.get("cost_usd") or 0 for r in train + val), 4),
                      "turns_mean": round(sum(r["n_turns"] for r in train + val) / len(train + val), 2),
                      "time": entry.get("time") or dt.datetime.now().isoformat(timespec="seconds")})
        history[k] = entry
        hist_path.write_text(json.dumps(sorted(history.values(), key=lambda h: h["k"]), indent=1))
        b = best()
        lv, la = entry["val_by_level"], entry["val_allowed_by_level"]
        print(f"v{k}: train {100 * entry['acc']:.1f}%, val {100 * entry['val_acc']:.1f}%, "
              f"{entry['turns_mean']} turns; best val v{b['k']} {100 * b['val_acc']:.1f}% | val by level "
              + " ".join(f"{l} {100 * lv[l]:.1f}" for l in lv) + " | allowed only "
              + " ".join(f"{l} {100 * la[l]:.1f}" for l in la), flush=True)
        if k - b["k"] >= args.patience:
            break
        prev_train = train

    b = best()
    shutil.copy(out / f"v{b['k']}.md", out / "v_star.md")
    shutil.copy(out / f"v{b['k']}.md", TEMPLATE)
    print(f"stopped after v{max(history)}; v* = v{b['k']} (val {100 * b['val_acc']:.1f}%, "
          f"train {100 * b['acc']:.1f}%), installed as {TEMPLATE.relative_to(REPO)}")


if __name__ == "__main__":
    main()
