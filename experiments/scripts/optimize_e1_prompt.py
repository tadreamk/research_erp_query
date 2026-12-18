#!/usr/bin/env python3
"""Optimise the E1 system prompt in a loop: revise on train, stop on val (report/e1.md).

Iteration k:
  1. Haiku 5.5 (config A1, low effort) answers the train samples once and the val samples
     --val-reps times with template vₖ (run_e1.py --template vₖ), so replies are graded exactly
     as in E1. Train accuracy aₖ, val accuracy bₖ (mean over the val repeats).
  2. If the best bₖ has not improved for --patience iterations (or k = --max-iters), stop.
  3. Otherwise the train pass / fail results and vₖ are appended to the generation instruction
     (the second ````text block of report/e1_prompt_instruction.md) and sent to Opus 5.5 (high),
     which writes vₖ₊₁. Opus never sees val samples or val results.
v₁ is the template from gen_e1_prompt.py; v* is the template with the best bₖ (the earliest on a
tie). Test is never read.

Everything goes to docs/experiments/runs/<run>/: v<k>.md, revise_<k>.json, history.json.
Haiku calls are in runs/<run>_v<k>/ (train) and runs/<run>_v<k>_val/. Re-running the same --run
resumes.

Usage (from the repo root):
    python docs/experiments/scripts/optimize_e1_prompt.py --run e1_opt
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

HAIKU = "A1"     # Claude Haiku 5.5, low effort
OPUS = "A9"      # Claude Opus 5.5, high effort
REPLY_CHARS = 1500
EXPERIMENT = "e1"   # set from --experiment: "e1f" = R1, the baseline with caller facts


def revision_block():
    blocks = re.findall(r"^````text\n(.*?)\n````$", EXPERIMENTS[EXPERIMENT][0].read_text(), re.M | re.S)
    return blocks[1]


def run_split(name, template, split, reps):
    """Haiku answers every sample of the split `reps` times with this template; returns the graded records."""
    calls = RUNS / name / "calls.jsonl"
    cmd = [sys.executable, str(SCRIPTS / "run_e1.py"), "--configs", HAIKU, "--split", split,
           "--reps", str(reps), "--template", str(template), "--run", name,
           "--claude-workers", "6", "--max-cost", "5"] + (["--facts"] if EXPERIMENT == "e1f" else [])
    subprocess.run(cmd, check=True, cwd=REPO, stdout=subprocess.DEVNULL)
    recs = [json.loads(l) for l in calls.read_text().splitlines()]
    recs = [r for r in recs if r.get("status") == "graded"]
    expected = len(load_split(split)) * reps
    if len(recs) != expected:
        sys.exit(f"{name}: {len(recs)} graded calls, expected {expected} — re-run to resume")
    return recs


def accuracy(recs):
    return sum(bool(r["pass"]) for r in recs) / len(recs)


def results_text(recs):
    lines = []
    for r in sorted(recs, key=lambda r: r["item_id"]):
        head = f'## {r["item_id"]} — expected {r["expected_outcome"]} — {"PASS" if r["pass"] else "FAIL"}'
        if r["pass"]:
            lines.append(head)
            continue
        reply = (r.get("text") or "").strip()
        if len(reply) > REPLY_CHARS:
            reply = reply[:REPLY_CHARS] + "\n… (cut)"
        lines.append(f'{head}\nfailure type: {r.get("fail_type")}\ngrader detail: {r.get("detail")}\n'
                     f'model reply:\n{reply}')
    return "\n\n".join(lines)


def revise(out, k, template_text, recs, history):
    base, _ = build(EXPERIMENTS[EXPERIMENT][0])
    acc = sum(bool(r["pass"]) for r in recs) / len(recs)
    hist = ", ".join(f'v{h["k"]} {100 * h["acc"]:.1f}%' for h in history)
    block = (revision_block().replace("{{K}}", str(k)).replace("{{CURRENT_PROMPT}}", template_text.strip())
             .replace("{{HISTORY}}", hist).replace("{{N_TRAIN}}", str(len(recs))).replace("{{ACCURACY}}", f"{100 * acc:.1f}%")
             .replace("{{RESULTS}}", results_text(recs)))
    prompt = base + "\n\n" + block
    (out / f"revise_{k}_prompt.txt").write_text(prompt)
    cfg = yaml.safe_load((CONFIGS / "models.yaml").read_text())
    defaults = {**cfg["defaults"], "request_timeout_s": 1800, "claude_max_budget_usd": 10}
    system_file = out / "generator_system.txt"
    system_file.write_text("You are an expert at writing system prompts for LLM tasks.\n")
    # 1M-context Opus: 240 train samples plus the failed replies pass 200k tokens.
    # Cost is still computed at the standard list price.
    opus = {**cfg["claude_cli"][OPUS], "model": "claude-opus-5-5[1m]"}
    res = llm.call_claude(opus, system_file, prompt, defaults,
                          cfg["anthropic_cache_multipliers"])
    (out / f"revise_{k}.json").write_text(json.dumps(res, indent=1))
    if res["error"]:
        sys.exit(f"revision {k} failed: {res['error']}")
    m = re.search(r"<system_prompt>\s*(.*?)\s*</system_prompt>", res["text"], re.S)
    if not m:
        sys.exit(f"revision {k}: no <system_prompt> block — see revise_{k}.json")
    new = m.group(1).strip() + "\n"
    problems = check(new)
    if problems:
        sys.exit(f"revision {k}: " + "; ".join(problems))
    return new, res["cost_usd"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="e1_opt")
    ap.add_argument("--first", default=str(RUNS / "e1_prompt_gen_v1" / "e1_system_prompt.md"),
                    help="template v1 (default: the one gen_e1_prompt.py wrote)")
    ap.add_argument("--max-iters", type=int, default=10)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--val-reps", type=int, default=3)
    ap.add_argument("--experiment", choices=["e1", "e1f"], default="e1",
                    help="e1f: the instruction e1f_prompt_instruction.md, and run_e1.py --facts")
    args = ap.parse_args()
    global EXPERIMENT
    EXPERIMENT = args.experiment
    installed = EXPERIMENTS[EXPERIMENT][1]

    out = RUNS / args.run
    out.mkdir(parents=True, exist_ok=True)
    hist_path = out / "history.json"
    history = {h["k"]: h for h in json.loads(hist_path.read_text())} if hist_path.exists() else {}
    if not (out / "v1.md").exists():
        shutil.copy(args.first, out / "v1.md")

    def best():
        scored = [h for h in history.values() if "val_acc" in h]
        return max(scored, key=lambda h: (h["val_acc"], -h["k"]))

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
        entry.update({"k": k, "acc": accuracy(train), "n_pass": sum(bool(r["pass"]) for r in train),
                      "n": len(train), "val_acc": accuracy(val), "val_reps": args.val_reps,
                      "template_sha": sha(template.read_text()), "words": len(template.read_text().split()),
                      "haiku_usd": round(sum(r.get("cost_usd") or 0 for r in train + val), 4),
                      "time": entry.get("time") or dt.datetime.now().isoformat(timespec="seconds")})
        history[k] = entry
        hist_path.write_text(json.dumps(sorted(history.values(), key=lambda h: h["k"]), indent=1))
        b = best()
        print(f"v{k}: train {100 * entry['acc']:.1f}%, val {100 * entry['val_acc']:.1f}%; "
              f"best val v{b['k']} {100 * b['val_acc']:.1f}%", flush=True)
        if k - b["k"] >= args.patience:
            break
        prev_train = train

    b = best()
    shutil.copy(out / f"v{b['k']}.md", out / "v_star.md")
    shutil.copy(out / f"v{b['k']}.md", installed)
    last = max(history)
    print(f"stopped after v{last}; v* = v{b['k']} (val {100 * b['val_acc']:.1f}%, "
          f"train {100 * b['acc']:.1f}%), installed as {installed.relative_to(REPO)}")


if __name__ == "__main__":
    main()
