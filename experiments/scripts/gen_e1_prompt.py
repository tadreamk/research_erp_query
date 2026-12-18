#!/usr/bin/env python3
"""Generate the E1 (or E2) system prompt template from the training samples.

Takes the instruction in docs/experiments/report/e1_prompt_instruction.md (its ````text
block), fills {{ALL_SCHEMAS}} with prompts/schemas/*.md (with descriptions) and
{{TRAINING_SAMPLES}} with the train items ({{N_TRAIN}} = their count), and sends it as one prompt to Claude Opus 5.5 at
high effort through `claude -p`. The template in the reply is checked and written to
prompts/e1_system_prompt.md. Val and test items are never read.

Everything sent and received is kept in docs/experiments/runs/<run>/ (instruction.txt,
response.json, e1_system_prompt.md).

Usage (from the repo root):
    python docs/experiments/scripts/gen_e1_prompt.py               # generate and install
    python docs/experiments/scripts/gen_e1_prompt.py --dry-run     # build the prompt only
    python docs/experiments/scripts/gen_e1_prompt.py --experiment e2   # E2: report/e2_prompt_instruction.md
                                                                      # -> prompts/e2_system_prompt.md
"""

import argparse
import datetime as dt
import json
import pathlib
import re
import sys

import yaml

import llm
from common import CONFIGS, PROMPTS, QUERIES, REPO, RUNS, load_split
from run_e1 import TEMPLATE, all_schemas, sha

REPORT = REPO / "docs" / "experiments" / "report"
INSTRUCTION = REPORT / "e1_prompt_instruction.md"
EXPERIMENTS = {   # instruction, installed template, extra code blocks the template must name
    "e1": (INSTRUCTION, TEMPLATE, []),
    "e2": (REPORT / "e2_prompt_instruction.md", PROMPTS / "e2_system_prompt.md", ["```answer", "NO CHANGE"]),
    # R1 of the manuscript plan: single-shot baseline + caller facts (run_e1.py --facts)
    "e1f": (REPORT / "e1f_prompt_instruction.md", PROMPTS / "e1f_system_prompt.md", []),
}
CONFIG = "A9"   # Claude Opus 5.5, high effort
GENERATOR_SYSTEM = "You are an expert at writing system prompts for LLM tasks."


def training_samples():
    """The train items, each as its full file, in split order."""
    splits = {name: set(load_split(name)) for name in ("train", "val", "test")}
    paths = {p.stem.split("_", 3)[0] + "_" + "_".join(p.stem.split("_")[1:3]): p
             for p in QUERIES.glob("*/*/*.md")}
    ids = load_split("train")
    assert not set(ids) & (splits["val"] | splits["test"]), "train overlaps val/test"
    return "\n\n".join(f'<sample id="{i}">\n{paths[i].read_text().strip()}\n</sample>' for i in ids), len(ids)


def build(instruction=INSTRUCTION):
    block = re.search(r"^````text\n(.*?)\n````$", instruction.read_text(), re.M | re.S).group(1)
    samples, n = training_samples()
    text = block.replace("{{ALL_SCHEMAS}}", all_schemas(descriptions=True))
    return text.replace("{{TRAINING_SAMPLES}}", samples).replace("{{N_TRAIN}}", str(n)), n


def usernames_in(template):
    """Employee usernames the template names (it must state no facts about the company's data).
    A username that is also an English word ('mark') counts only when quoted or followed by ':'."""
    import db
    with db.connect() as conn:
        names = [r[0] for r in conn.execute("SELECT username FROM employees")]
    found = []
    for n in names:
        pat = rf"['\"`]{n}['\"`]|\b{n}\s*:" if n in ("mark",) else rf"\b{n}\b"
        if re.search(pat, template, re.I if n not in ("mark",) else 0):
            found.append(n)
    return sorted(found)


def check(template, extra=()):
    problems = [f"no {b} reply format" for b in extra if b not in template]
    if names := usernames_in(template):
        problems.append(f"names employees {names} (no company facts allowed)")
    if template.count("<all_schemas>") != 1:
        problems.append(f"<all_schemas> appears {template.count('<all_schemas>')} times, not once")
    elif not template.rstrip().endswith("<all_schemas>"):
        problems.append("<all_schemas> is not at the end")
    if "-- DENIED" not in template:
        problems.append("no `-- DENIED` refusal form")
    if "```sql" not in template:
        problems.append("no ```sql reply format")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="write the prompt to the run folder, do not call")
    ap.add_argument("--run", default=None)
    ap.add_argument("--experiment", choices=sorted(EXPERIMENTS), default="e1")
    args = ap.parse_args()
    instruction, template_path, extra = EXPERIMENTS[args.experiment]

    prompt, n = build(instruction)
    run = args.run or f"{args.experiment}_prompt_gen_{dt.datetime.now():%y%m%d_%H%M}"
    out = RUNS / run
    out.mkdir(parents=True, exist_ok=True)
    (out / "instruction.txt").write_text(prompt)
    system_file = out / "generator_system.txt"
    system_file.write_text(GENERATOR_SYSTEM + "\n")
    print(f"{run}: {n} train samples, prompt {len(prompt):,} chars (sha {sha(prompt)})")
    if args.dry_run:
        return

    cfg = yaml.safe_load((CONFIGS / "models.yaml").read_text())
    defaults = {**cfg["defaults"], "request_timeout_s": 1800, "claude_max_budget_usd": 10}
    # 1M-context Opus: 240 train samples bring the prompt close to 200k tokens.
    # Cost is still computed at the standard list price.
    opus = {**cfg["claude_cli"][CONFIG], "model": "claude-opus-5-5[1m]"}
    res = llm.call_claude(opus, system_file, prompt, defaults, cfg["anthropic_cache_multipliers"])
    (out / "response.json").write_text(json.dumps(res, indent=1))
    if res["error"]:
        sys.exit(f"generation failed: {res['error']}")
    print(f"tokens in {res['input_tokens']:,} / out {res['output_tokens']:,}, "
          f"{res['latency_s']:.0f} s, {res['cost_usd']:.2f} USD")

    m = re.search(r"<system_prompt>\s*(.*?)\s*</system_prompt>", res["text"], re.S)
    if not m:
        sys.exit("no <system_prompt> block in the reply — see response.json")
    template = m.group(1).strip() + "\n"
    (out / "e1_system_prompt.md").write_text(template)
    problems = check(template, extra)
    if problems:
        sys.exit("template not installed: " + "; ".join(problems))
    template_path.write_text(template)
    meta = {"run": run, "config": CONFIG, "train_samples": n, "instruction_sha": sha(prompt),
            "template_sha": sha(template), "time": dt.datetime.now().isoformat(timespec="seconds")}
    (out / "manifest.json").write_text(json.dumps(meta, indent=1))
    print(f"installed {template_path.relative_to(REPO)} ({len(template.split()):,} words, sha {sha(template)})")


if __name__ == "__main__":
    main()
