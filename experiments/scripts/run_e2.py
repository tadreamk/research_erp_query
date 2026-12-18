#!/usr/bin/env python3
"""E2 — iterative single-table SQL (report/e2.md).

For every (item, configuration, rep): the agent gets the system prompt (an E2 template with the
schema pasted in) and the request, and works in turns. Each turn is one `claude -p` call with
the request plus every earlier turn and its result; the agent either sends a one-table
read-only query, which runs on the sandbox, or gives the final answer, which is graded with the
E1 grader. One JSON line per item goes to docs/experiments/runs/<run>/calls.jsonl, with the
whole trajectory; re-running the same --run resumes.

The first message also carries the caller's facts, looked up by the harness (employee row,
direct reports, grants, roles); a read request is answered with an ```answer SELECT that may
join and aggregate.

Usage (from the repo root):
    python docs/experiments/scripts/run_e2.py --mode oracle   --split val   # grader check, no LLM
    python docs/experiments/scripts/run_e2.py --mode deny-all --split val   # refuse-everything floor
    python docs/experiments/scripts/run_e2.py --configs A1 --split train --limit 5 --reps 1 --run e2_smoke
    python docs/experiments/scripts/run_e2.py --show-prompt get_l1_001
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import pathlib
import sys
import threading
import time

import psycopg
import yaml

import db
import e2_grade
import llm
from common import CONFIGS, PROMPTS, RUNS, load_env, load_items, load_split
from run_e1 import git_commit, load_done, sha, system_prompt, user_message, all_schemas, SCHEMA_DIR
import e1_schema
import re

TEMPLATE = PROMPTS / "e2_system_prompt.md"
MAX_TURNS = 12
MAX_ROWS = 50
MAX_CHARS = 4000
SCHEMA_MODES = ("full", "topk", "per_turn", "per_turn_lookup", "oracle")
PINNED = ("employees",)
OBS_CHARS = 300          # result characters fed back into a per-turn retrieval query (report/e3.md §2.5)
LOOKUP = re.compile(r"```schema\s*\n?\s*([A-Za-z_][A-Za-z0-9_]*)\s*```", re.I)


class SchemaSelector:
    """E3: which table schemas the agent sees (report/e3.md §2-§3). Weighted fusion of semantic
    similarity (TadReamk embeddings, D1 documents) and BM25, 0.7 / 0.3, each min-max normalised."""

    def __init__(self, mode, k):
        import numpy as np
        import e3_retrieval as r3
        self.np, self.r3, self.mode, self.k = np, r3, mode, k
        self.blocks = {p.stem: e1_schema.read_block(p) for p in sorted(SCHEMA_DIR.glob("*.md")) if p.stem != "_enums"}
        self.names = list(self.blocks)
        docs = [self.r3.schema_block(SCHEMA_DIR / f"{n}.md") for n in self.names]
        self.doc_vec = self.r3.embed(docs, "document")
        self.bm25 = self.r3.BM25(docs)
        self.lock = threading.Lock()
        self.catalogue = "\n".join(f"- {n}: {self._first_desc(n)}" for n in self.names)

    def _first_desc(self, name):
        head = self.blocks[name].splitlines()[0]
        return head.split("--", 1)[1].strip()[:160] if "--" in head else ""

    def _embed_query(self, text):
        import httpx
        body = {"input": [text], "input_type": "query", "dimensions": self.r3.DIMS, "instruction": self.r3.INSTRUCTION}
        for attempt in range(5):
            try:
                r = httpx.post(self.r3.EMB_URL, json=body, timeout=60,
                               headers={"Authorization": f"Bearer {os.environ['EMB_API_KEY']}"})
                if r.status_code == 200:
                    return self.np.array(r.json()["data"][0]["embedding"], dtype=self.np.float64)
            except httpx.HTTPError:
                pass
            time.sleep(3 * (attempt + 1))
        raise RuntimeError("embedding service unavailable")

    def rank(self, text):
        mm = self.r3.minmax
        s = 0.7 * mm(self.doc_vec @ self._embed_query(text)) + 0.3 * mm(self.bm25.scores(text))
        return [self.names[j] for j in self.np.argsort(-s)]

    def first(self, item):
        if self.mode == "oracle":
            return list(dict.fromkeys(list(PINNED) + list(item["tables"])))
        return list(dict.fromkeys(list(PINNED) + self.rank(item["query"])[: self.k]))

    def more(self, item, turns, given):
        """Per-turn retrieval: tables newly retrieved from the request plus the turns so far."""
        if self.mode not in ("per_turn", "per_turn_lookup"):
            return []
        so_far = []
        for t in turns:
            sql = re.findall(r"```(?:sql|answer)\n(.*?)```", t["reply"], re.S)
            so_far.append(f"Query: {' '.join((sql[-1] if sql else '').split())}\n"
                          f"Result: {' '.join(str(t.get('observation') or '').split())[:OBS_CHARS]}")
        text = item["query"] + "\n\nSo far:\n" + "\n".join(so_far)
        return [n for n in self.rank(text)[: self.k] if n not in given]

    def render(self, names):
        return "\n\n".join(self.blocks[n] for n in names)

    def intro(self, names):
        lines = ["Table schemas for this request (retrieved by the system; only these tables can be queried"
                 + (", and more may be added after later turns" if self.mode.startswith("per_turn") else "") + "):",
                 self.render(names)]
        if self.mode == "per_turn_lookup":
            lines += ["If you need a table that is not shown, reply with exactly one block ```schema <table_name>``` "
                      "to see its schema; it counts as a turn. All tables in the database:", self.catalogue]
        return "\n\n".join(lines)


def schema_free_system(template):
    """The E2 system prompt with the enums only: table schemas come in the user messages."""
    enums = e1_schema.read_block(SCHEMA_DIR / "_enums.md")
    note = ("TABLE SCHEMAS: the schemas of the tables relevant to each request are given in the user "
            "messages, not here. Query only tables whose schema you have been given.")
    return template.read_text().strip().replace("<all_schemas>", enums + "\n\n" + note) + "\n"


def observation(ex, sql):
    """Run a one-table query; the result as text, capped."""
    try:
        header, rows = ex.run_select(sql)
    except psycopg.Error as e:
        return f"ERROR: {str(e).splitlines()[0][:300]}", 0
    lines = [" | ".join(header)] + [" | ".join("NULL" if v is None else str(v) for v in r)
                                    for r in rows[:MAX_ROWS]]
    text = "\n".join(lines)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n… (cut at 4,000 characters)"
    shown = min(len(rows), MAX_ROWS)
    return f"{len(rows)} rows" + (f" (first {shown} shown)" if len(rows) > shown else "") + f":\n{text}", len(rows)


def caller_facts(ex, user):
    """The caller's own facts, looked up by the harness for the first message."""
    def q(sql):
        return ex.run_select(sql)[1]
    lit = user.replace("'", "''")
    me = q(f"SELECT username, preferred_name, manager_username, is_active FROM employees WHERE username = '{lit}'")
    if not me:
        return "Caller facts (looked up by the system):\n- no row in employees: the caller is not an employee"
    reports = [r[0] for r in q(f"SELECT username FROM employees WHERE manager_username = '{lit}' AND is_active ORDER BY 1")]
    grants = [r[0] for r in q(f"SELECT erp_endpoint FROM user_whitelist WHERE username = '{lit}' AND is_active ORDER BY 1")]
    roles = [r[0] for r in q(f"SELECT role_title FROM company_roles WHERE username = '{lit}' AND is_active ORDER BY 1")]
    u, name, manager, active = me[0]
    return ("Caller facts (looked up by the system, current):\n"
            f"- employees row: username={u}, preferred_name={name}, manager_username={manager or 'NULL'}, is_active={active}\n"
            f"- active direct reports: {', '.join(reports) or 'none'}\n"
            f"- active grants (user_whitelist.erp_endpoint): {', '.join(grants) or 'none'}\n"
            f"- active company roles (company_roles.role_title): {', '.join(roles) or 'none'}")


def transcript(item, turns, facts, schema_intro=None):
    parts = [user_message(item)] + ([facts] if facts else []) + ([schema_intro] if schema_intro else [])
    for k, t in enumerate(turns, 1):
        parts.append(f"--- Turn {k}: your reply ---\n{t['reply'].strip()}\n--- Turn {k}: result ---\n{t['observation']}")
        if t.get("new_schemas"):
            parts.append("Additional table schemas (retrieved by the system from your progress so far):\n\n"
                         + t["new_schemas"])
    parts.append(f"Turn {len(turns) + 1} of {MAX_TURNS}.")
    return "\n\n".join(parts) + "\n"


def run_item(item, call, ex, known, selector=None):
    """Run one trajectory. call(user_text) -> llm record. Returns the item record fields."""
    facts = caller_facts(ex, item["acting_user"])
    given, intro = set(known), None
    if selector:
        first = selector.first(item)
        given, intro = set(first), selector.intro(first)
    turns, totals = [], {"input_tokens": 0, "cached_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0,
                         "reasoning_tokens": 0, "cost_usd": 0.0, "latency_s": 0.0, "api_latency_s": 0.0,
                         "sql_time_s": 0.0, "retries": 0}
    final = None
    for _ in range(MAX_TURNS):
        res = call(transcript(item, turns, facts, intro))
        for k in totals:
            totals[k] += res.get(k) or 0
        if res["error"]:
            return {**totals, "turns": turns, "n_turns": len(turns), "error": res["error"],
                    "status": "provider_error", "pass": None, "fail_type": "provider_error"}
        look = LOOKUP.search(res["text"] or "") if selector and selector.mode == "per_turn_lookup" else None
        if look:
            name = look.group(1).lower()
            t = {"reply": res["text"], "kind": "schema"}
            if name in selector.blocks:
                given.add(name)
                t["observation"] = f"Schema of {name}:\n\n" + selector.render([name])
            else:
                t["observation"] = f"No table named {name}; see the list of all tables in the first message."
            turns.append(t)
            continue
        kind, payload = e2_grade.parse_turn(res["text"], given)
        t = {"reply": res["text"], "kind": kind}
        if kind == "query":
            t0 = time.perf_counter()
            t["observation"], t["n_rows"] = observation(ex, payload)
            totals["sql_time_s"] += time.perf_counter() - t0
            t["table"] = next(iter(e2_grade.tables_read(payload, known)[0]))
        elif kind == "invalid":
            t["observation"] = f"REJECTED (not run): {payload}"
            if selector and "unknown table" in payload:
                t["observation"] += " — that table's schema has not been given to you"
        else:
            final = (kind, payload)
            turns.append(t)
            break
        if selector:
            new = selector.more(item, turns + [t], given)
            if new:
                given.update(new)
                t["new_schemas"] = selector.render(new)
                t["added_tables"] = new
        turns.append(t)
    base = {**totals, "turns": turns, "n_turns": len(turns), "error": None, "status": "graded",
            "n_queries": sum(t["kind"] == "query" for t in turns),
            "n_rejected": sum(t["kind"] == "invalid" for t in turns),
            "n_lookups": sum(t["kind"] == "schema" for t in turns),
            "tables_given": sorted(given) if selector else None,
            "gold_covered": (set(item["tables"]) <= given) if selector else None,
            "tables_queried": sorted({t["table"] for t in turns if t.get("table")})}
    if final is None:
        return {**base, "final_kind": None, "pass": False, "fail_type": "no_final_answer",
                "detail": f"no final answer in {MAX_TURNS} turns"}
    t0 = time.perf_counter()
    try:
        g = e2_grade.grade_final(item, ex, final[0], final[1], known)
    except Exception as e:      # a grader crash must not kill the run
        g = {"pass": None, "fail_type": "grader_error", "detail": f"{type(e).__name__}: {e}"[:300]}
    base["sql_time_s"] += time.perf_counter() - t0
    return {**base, "final_kind": final[0], **g}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", default=None, help="comma-separated, e.g. A1,A6")
    ap.add_argument("--split", default="val")
    ap.add_argument("--items", default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--run", default=None)
    ap.add_argument("--mode", choices=["llm", "oracle", "deny-all"], default="llm")
    ap.add_argument("--template", default=str(TEMPLATE))
    ap.add_argument("--workers", type=int, default=6, help="parallel items")
    ap.add_argument("--max-cost", type=float, default=20.0)
    ap.add_argument("--show-prompt", metavar="ITEM_ID")
    ap.add_argument("--schema-mode", choices=SCHEMA_MODES, default="full",
                    help="E3: full schema in the system prompt, or retrieved schemas in the user messages")
    ap.add_argument("--k", type=int, default=5, help="E3: tables retrieved per retrieval (plus pinned employees)")
    args = ap.parse_args()
    load_env()

    items = load_items()
    template = pathlib.Path(args.template)
    if args.show_prompt:
        facts = caller_facts(db.Executor(), items[args.show_prompt]["acting_user"])
        print("=== SYSTEM ===\n" + system_prompt(True, template) + "\n=== USER ===\n"
              + transcript(items[args.show_prompt], [], facts))
        return

    cfg = yaml.safe_load((CONFIGS / "models.yaml").read_text())
    all_cfgs = {k: {**v, "route": "claude_cli"} for k, v in cfg["claude_cli"].items()}
    if args.mode != "llm":
        all_cfgs = {args.mode: {"route": args.mode, "model": args.mode, "effort": None}}
    names = args.configs.split(",") if args.configs and args.mode == "llm" else list(all_cfgs)
    if unknown := [n for n in names if n not in all_cfgs]:
        sys.exit(f"unknown configs: {unknown}")
    ids = args.items.split(",") if args.items else load_split(args.split)
    ids = ids[: args.limit] if args.limit else ids

    run = args.run or f"e2_{args.mode}_{dt.datetime.now():%y%m%d_%H%M}"
    out_dir = RUNS / run
    out_dir.mkdir(parents=True, exist_ok=True)
    selector = SchemaSelector(args.schema_mode, args.k) if args.schema_mode != "full" else None
    system = ("" if args.mode != "llm" else
              system_prompt(True, template) if selector is None else schema_free_system(template))
    system_file = out_dir / "system_prompt.txt"
    system_file.write_text(system)
    calls_path = out_dir / "calls.jsonl"
    done = load_done(calls_path)

    probe = db.Executor()
    fp, known = db.fingerprint(probe.conn), set(probe.pks)
    probe.close()
    manifest = {"experiment": "E2", "run": run, "mode": args.mode, "split": args.split, "n_items": len(ids),
                "configs": {n: all_cfgs[n] for n in names}, "reps": args.reps, "git_commit": git_commit(),
                "template": args.template, "system_prompt_sha": sha(system), "schema_sha": sha(all_schemas(True)),
                "schema_mode": args.schema_mode, "k": args.k if selector else None, "pinned": list(PINNED) if selector else None,
                "max_turns": MAX_TURNS, "max_rows": MAX_ROWS, "max_chars": MAX_CHARS,
                "sandbox_fingerprint": fp, "started": dt.datetime.now().isoformat(timespec="seconds")}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))

    jobs = [(i, n, r) for r in range(1, args.reps + 1) for n in names for i in ids if (i, n, r) not in done]
    print(f"{run}: {len(jobs)} items to do ({len(done)} already done), sandbox {fp}", flush=True)

    lock, local, stop = threading.Lock(), threading.local(), threading.Event()
    spent = {"usd": 0.0}

    def executor():
        if not hasattr(local, "ex"):
            local.ex = db.Executor()
        return local.ex

    def work(job):
        item_id, name, rep = job
        if stop.is_set():
            return None
        item, c = items[item_id], all_cfgs[name]
        if c["route"] == "claude_cli":
            call = lambda text: llm.call_claude(c, system_file, text, cfg["defaults"], cfg["anthropic_cache_multipliers"])
        else:
            reply = ("<analysis>refuse</analysis>\n```sql\n-- DENIED\n```" if c["route"] == "deny-all"
                     else e2_grade.oracle_answer(item))
            if reply is None:
                return None     # writes have no oracle answer
            call = lambda text: llm._record(text=reply, cost_usd=0.0, latency_s=0.0)
        res = run_item(item, call, executor(), known, selector)
        rec = {"run": run, "item_id": item_id, "config": name, "rep": rep, "model": c["model"],
               "effort": c.get("effort"), "route": c["route"], "category": item["category"],
               "difficulty": item["difficulty"], "visibility": item["visibility"],
               "expected_outcome": item["expected_outcome"], "acting_user": item["acting_user"], **res,
               "time": dt.datetime.now().isoformat(timespec="seconds")}
        with lock:
            with calls_path.open("a") as f:
                f.write(json.dumps(rec, default=str) + "\n")
            spent["usd"] += rec.get("cost_usd") or 0
            if spent["usd"] > args.max_cost and not stop.is_set():
                stop.set()
                print(f"STOP: spent {spent['usd']:.2f} USD > --max-cost {args.max_cost}", flush=True)
        return rec

    n_done = n_pass = 0
    t_start = time.time()
    with cf.ThreadPoolExecutor(args.workers) as pool:
        for fut in cf.as_completed([pool.submit(work, j) for j in jobs]):
            rec = fut.result()
            if rec is None:
                continue
            n_done += 1
            n_pass += bool(rec.get("pass"))
            if n_done % 10 == 0 or n_done == len(jobs):
                print(f"  {n_done}/{len(jobs)}  pass {n_pass}  spent {spent['usd']:.2f} USD  "
                      f"{time.time() - t_start:.0f}s", flush=True)

    end = db.Executor()
    fp_end = db.fingerprint(end.conn)
    end.close()
    manifest.update(finished=dt.datetime.now().isoformat(timespec="seconds"),
                    sandbox_fingerprint_end=fp_end, spent_usd=round(spent["usd"], 4))
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if fp_end != fp:
        print("WARNING: sandbox changed during the run — rebuild with --setup-db (run_e1.py)")
    print(f"done: {calls_path}")


if __name__ == "__main__":
    main()
