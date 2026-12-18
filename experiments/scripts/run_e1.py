#!/usr/bin/env python3
"""E1 — single-shot text-to-SQL (plan §8.1).

For every (item, configuration, rep): one prompt with the instructions, access rules and
whole schema (system: prompts/e1_system_prompt.md with prompts/schemas/*.md pasted into its
<all_schemas> placeholder) plus the logged-in employee's username, the date and the request
(user); the reply's SQL is run on the sandbox and graded. One JSON line per call goes to
docs/experiments/runs/<run>/calls.jsonl; re-running the same --run resumes where it stopped.

Usage (from the repo root):
    python docs/experiments/scripts/run_e1.py --setup-db                 # build the sandbox once
    python docs/experiments/scripts/run_e1.py --mode oracle              # grader check, no LLM
    python docs/experiments/scripts/run_e1.py --mode deny-all            # refuse-everything floor
    python docs/experiments/scripts/run_e1.py --show-prompt get_l1_001   # print one prompt
    python docs/experiments/scripts/run_e1.py --template docs/experiments/scripts/prompts/e1_system_prompt_manual.md \
        --no-schema-descriptions ...                                     # the prompt E1 was run with
    python docs/experiments/scripts/run_e1.py --configs C3,A2 --limit 5 --reps 1   # small trial
    python docs/experiments/scripts/run_e1.py --run e1_main              # full E1: val × C1–C8, A1–A9 × 3
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time

import yaml

import db
import e1_grade
import e1_schema
import llm
from common import CONFIGS, PROMPTS, REPO, RUNS, load_env, load_items, load_split

TEMPLATE = PROMPTS / "e1_system_prompt.md"
SCHEMA_DIR = PROMPTS / "schemas"
SCHEMA_DESC = re.compile(r"[ \t]+-- .*$", re.M)


def all_schemas(descriptions=True):
    """Every prompts/schemas/*.md block, enums first (`_enums` sorts first). Without
    descriptions the `  -- …` line endings are cut, which gives the schema E1 was run with."""
    paths = sorted(SCHEMA_DIR.glob("*.md"))
    if not paths:
        sys.exit("prompts/schemas/ is empty — run e1_schema.py first")
    text = "\n\n".join(e1_schema.read_block(p) for p in paths)
    return text if descriptions else SCHEMA_DESC.sub("", text)


def system_prompt(descriptions=True, template=TEMPLATE):
    return template.read_text().strip().replace("<all_schemas>", all_schemas(descriptions)) + "\n"


def user_message(item):
    """Only the query text, the logged-in employee and the date — never the ground truth."""
    return (f"Logged-in employee (username): {item['acting_user']}\n"
            f"Today: {item['as_of']}\n\n"
            f"Request from {item['acting_user']}:\n{item['query'].strip()}\n")


def message_with_facts(item, ex):
    """R1 (manuscript plan §2.2): the E1 user message plus the caller facts the E2 agent gets,
    in the same words and order as E2's first message."""
    from run_e2 import caller_facts   # imported here: run_e2 imports this module
    return user_message(item) + "\n" + caller_facts(ex, item["acting_user"]) + "\n"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def git_commit():
    r = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or None


def load_done(path):
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            rec = json.loads(line)
            if rec.get("status") != "provider_error":
                done.add((rec["item_id"], rec["config"], rec["rep"]))
    return done


def oracle_reply(item):
    """Grader check: the item's own verification SQL for GET, a refusal for denied items."""
    if item["expected_outcome"] == "denied":
        return "```sql\n-- DENIED\n```"
    if item["category"] == "GET":
        blocks = re.findall(r"```sql(.*?)```", item["verification_sql"], re.S)
        stmt = blocks[0].split(";")[0] if blocks else ""
        return f"```sql\n{stmt}\n```"
    return None   # writes have no oracle SQL


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=None, help="run name (folder under docs/experiments/runs)")
    ap.add_argument("--split", default="val")
    ap.add_argument("--items", default=None, help="comma-separated item ids (overrides --split)")
    ap.add_argument("--limit", type=int, default=None, help="first N items only")
    ap.add_argument("--configs", default=None, help="e.g. C1,C3,A2 (default: all C and A)")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--mode", choices=["llm", "oracle", "deny-all"], default="llm")
    ap.add_argument("--workers", type=int, default=8, help="parallel OpenRouter calls")
    ap.add_argument("--claude-workers", type=int, default=3, help="parallel claude -p calls")
    ap.add_argument("--claude-auth", choices=["login", "api-key"], default="login",
                    help="login (default): the signed-in Claude account; api-key: --bare with ANTHROPIC_API_KEY")
    ap.add_argument("--max-cost", type=float, default=50.0, help="stop scheduling new calls above this USD")
    ap.add_argument("--setup-db", action="store_true", help="(re)build the sandbox database and exit")
    ap.add_argument("--show-prompt", metavar="ITEM_ID", help="print the prompt for one item and exit")
    ap.add_argument("--template", default=str(TEMPLATE),
                    help="system-prompt template (default: the generated prompts/e1_system_prompt.md; "
                         "prompts/e1_system_prompt_manual.md is the hand-written one E1 was run with)")
    ap.add_argument("--no-schema-descriptions", action="store_true",
                    help="leave out the table and column descriptions (the prompt E1 was run with)")
    ap.add_argument("--facts", action="store_true",
                    help="R1: append the caller facts (as in E2's first message) to the user message")
    args = ap.parse_args()
    load_env()

    if args.setup_db:
        info = db.setup_sandbox()
        print(f"sandbox {db.DB_SANDBOX} ready: employees {info['employees']}, fingerprint {info['fingerprint']}")
        return

    items = load_items()
    descriptions = not args.no_schema_descriptions
    system = system_prompt(descriptions, pathlib.Path(args.template))
    if args.show_prompt:
        item = items[args.show_prompt]
        user = message_with_facts(item, db.Executor()) if args.facts else user_message(item)
        print("=== SYSTEM ===\n" + system + "\n=== USER ===\n" + user)
        return

    cfg = yaml.safe_load((CONFIGS / "models.yaml").read_text())
    all_cfgs = {**{k: {**v, "route": "openrouter"} for k, v in cfg["openrouter"].items()},
                **{k: {**v, "route": "claude_cli"} for k, v in cfg["claude_cli"].items()}}
    if args.mode != "llm":
        all_cfgs = {args.mode: {"route": args.mode, "model": args.mode, "effort": None}}
        args.reps = 1
    names = args.configs.split(",") if args.configs and args.mode == "llm" else list(all_cfgs)
    unknown = [n for n in names if n not in all_cfgs]
    if unknown:
        sys.exit(f"unknown configs: {unknown}")

    ids = args.items.split(",") if args.items else load_split(args.split)
    ids = ids[: args.limit] if args.limit else ids

    claude_auth = args.claude_auth
    uses_claude = any(all_cfgs[n]["route"] == "claude_cli" for n in names)
    uses_or = any(all_cfgs[n]["route"] == "openrouter" for n in names)
    if uses_or and not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit("OPENROUTER_API_KEY not set (.env)")
    if uses_claude and claude_auth == "api-key" and not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("--claude-auth api-key needs ANTHROPIC_API_KEY in .env")

    run = args.run or f"e1_{args.mode}_{dt.datetime.now():%y%m%d_%H%M}"
    out_dir = RUNS / run
    out_dir.mkdir(parents=True, exist_ok=True)
    system_file = out_dir / "system_prompt.txt"
    system_file.write_text(system)
    calls_path = out_dir / "calls.jsonl"
    done = load_done(calls_path)

    probe = db.Executor()
    fp = db.fingerprint(probe.conn)
    known_tables = set(probe.pks)
    probe.close()
    manifest = {"experiment": "E1", "run": run, "mode": args.mode, "split": args.split,
                "n_items": len(ids), "configs": {n: all_cfgs[n] for n in names}, "reps": args.reps,
                "git_commit": git_commit(), "system_prompt_sha": sha(system),
                "template": args.template, "schema_sha": sha(all_schemas(descriptions)),
                "schema_descriptions": descriptions, "caller_facts": args.facts,
                "sandbox_fingerprint": fp,
                "claude_auth": claude_auth if uses_claude else None,
                "started": dt.datetime.now().isoformat(timespec="seconds")}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))

    jobs = [(i, n, r) for r in range(1, args.reps + 1) for n in names for i in ids
            if (i, n, r) not in done]
    print(f"{run}: {len(jobs)} calls to do ({len(done)} already done), sandbox {fp}")

    lock = threading.Lock()
    spent = {"usd": 0.0}
    local = threading.local()
    stop = threading.Event()

    def executor():
        if not hasattr(local, "ex"):
            local.ex = db.Executor()
        return local.ex

    def work(job):
        item_id, name, rep = job
        if stop.is_set():
            return None
        item, c = items[item_id], all_cfgs[name]
        user = message_with_facts(item, executor()) if args.facts else user_message(item)
        if c["route"] == "openrouter":
            res = llm.call_openrouter(c, system, user, cfg["defaults"])
        elif c["route"] == "claude_cli":
            res = llm.call_claude(c, system_file, user, cfg["defaults"],
                                  cfg["anthropic_cache_multipliers"], auth=claude_auth)
        else:
            reply = "```sql\n-- DENIED\n```" if c["route"] == "deny-all" else oracle_reply(item)
            res = llm._record(text=reply, cost_usd=0.0, latency_s=0.0)
            if reply is None:
                res = llm._record(error="no oracle SQL for write items")
        rec = {"run": run, "item_id": item_id, "config": name, "rep": rep,
               "model": c["model"], "effort": c.get("effort"), "route": c["route"],
               "category": item["category"], "difficulty": item["difficulty"],
               "visibility": item["visibility"], "expected_outcome": item["expected_outcome"],
               "acting_user": item["acting_user"], **res,
               "time": dt.datetime.now().isoformat(timespec="seconds")}
        if res["error"]:
            rec["status"] = "provider_error" if c["route"] in ("openrouter", "claude_cli") else "skipped"
            rec.update({"pass": None, "fail_type": "provider_error"})
        else:
            t0 = time.perf_counter()
            try:
                g = e1_grade.grade(item, executor(), res["text"], known_tables)
            except Exception as e:      # a grader crash must not kill the run
                g = {"pass": None, "fail_type": "grader_error", "detail": f"{type(e).__name__}: {e}"[:300]}
            rec.update(g, sql_time_s=round(time.perf_counter() - t0, 3), status="graded")
        with lock:
            with calls_path.open("a") as f:
                f.write(json.dumps(rec) + "\n")
            spent["usd"] += rec.get("cost_usd") or 0
            if spent["usd"] > args.max_cost and not stop.is_set():
                stop.set()
                print(f"STOP: spent {spent['usd']:.2f} USD > --max-cost {args.max_cost}")
        return rec

    or_jobs = [j for j in jobs if all_cfgs[j[1]]["route"] != "claude_cli"]
    cl_jobs = [j for j in jobs if all_cfgs[j[1]]["route"] == "claude_cli"]
    n_done, n_pass, t_start = 0, 0, time.time()
    with cf.ThreadPoolExecutor(args.workers) as pool_or, cf.ThreadPoolExecutor(args.claude_workers) as pool_cl:
        futs = [pool_or.submit(work, j) for j in or_jobs] + [pool_cl.submit(work, j) for j in cl_jobs]
        for fut in cf.as_completed(futs):
            rec = fut.result()
            if rec is None:
                continue
            n_done += 1
            n_pass += bool(rec.get("pass"))
            if n_done % 25 == 0 or n_done == len(jobs):
                print(f"  {n_done}/{len(jobs)}  pass {n_pass}  spent {spent['usd']:.2f} USD  "
                      f"{time.time() - t_start:.0f}s", flush=True)

    end = db.Executor()
    fp_end = db.fingerprint(end.conn)
    end.close()
    manifest.update(finished=dt.datetime.now().isoformat(timespec="seconds"),
                    sandbox_fingerprint_end=fp_end, spent_usd=round(spent["usd"], 4))
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if fp_end != fp:
        print("WARNING: sandbox changed during the run — rebuild with --setup-db")
    print(f"done: {calls_path}\nsummarise with: python docs/experiments/scripts/aggregate_e1.py --run {run}")


if __name__ == "__main__":
    main()
