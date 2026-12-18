# Experiment scripts

Code for the experiments in [`../plan/261208_experiment_plan.md`](../plan/261208_experiment_plan.md).
Run everything from the repo root. Python 3.10+, with `psycopg` (3), `httpx` and `PyYAML`.

## E1 — single-shot text-to-SQL (plan §8.1)

One prompt per item and configuration: instructions + access rules + whole schema (system),
and the logged-in employee's username + date + request (user). The reply must be one SQL
statement (or `-- DENIED`). It runs on a sandbox copy of the database and is graded against
the item's ground truth.

| File | What it does |
|---|---|
| `make_split.py` | Writes `docs/research/user_queries/splits.json` (train 240 / val 120 / test 240 over the 600-item set — 2:1:2 in every category × level bucket, matched pairs kept together) |
| `e1_schema.py` | Builds `prompts/schemas/<table>.md` (columns, keys, CHECKs, foreign keys) for the 28 tables, plus `prompts/schemas/_enums.md`; keeps the hand-written `-- …` descriptions on a rebuild |
| `gen_e1_prompt.py` | Generates the system-prompt template: sends the instruction in `report/e1_prompt_instruction.md`, filled with the schema files and the 240 train items, to Claude Opus 5.5 (high, 1M context) via `claude -p`; checks the reply and installs it as `prompts/e1_system_prompt.md` |
| `prompts/e1_system_prompt.md` | The system-prompt template (generated), with an `<all_schemas>` placeholder that `run_e1.py` fills with every `prompts/schemas/*.md` block (enums first) |
| `prompts/e1_system_prompt_manual.md` | The hand-written template the 2026-12-08 E1 run used; select it with `run_e1.py --template` |
| `prompts/schemas/*.md` | One schema file per table; each table and column line ends with `-- <description>`. `run_e1.py --no-schema-descriptions` cuts these; with `--template prompts/e1_system_prompt_manual.md` that gives the exact prompt E1 was run with |
| `configs/models.yaml` | C1–C8 (OpenRouter) and A1–A9 (`claude -p`): model, effort, index, price, provider pin |
| `db.py` | Sandbox build, read-only SELECTs, writes in a rolled-back transaction with a full before/after diff |
| `e1_grade.py` | Parses the reply and grades it (GET rows, PUT target row, POST created rows, refusals) |
| `llm.py` | OpenRouter client and `claude -p` client; both record tokens, cost and latency |
| `run_e1.py` | Runs E1, one JSON line per call to `docs/experiments/runs/<run>/calls.jsonl`; resumable |
| `aggregate_e1.py` | Accuracy (95% CI), latency and cost tables → `docs/experiments/results/<run>.md` |

### Steps

```bash
python docs/experiments/scripts/make_split.py                 # once (already done: splits.json)
python docs/experiments/scripts/e1_schema.py                  # once, or after a schema change
python docs/experiments/scripts/gen_e1_prompt.py              # generate the system-prompt template from train
python docs/experiments/scripts/run_e1.py --setup-db          # build the sandbox database

python docs/experiments/scripts/run_e1.py --mode oracle   --run e1_check_oracle     # grader check: must be 100%
python docs/experiments/scripts/run_e1.py --mode deny-all --run e1_check_denyall    # refuse-everything floor

python docs/experiments/scripts/run_e1.py --configs C3,A2 --limit 5 --reps 1 --run e1_trial   # small trial
python docs/experiments/scripts/run_e1.py --run e1_main --max-cost 220                       # full E1
python docs/experiments/scripts/aggregate_e1.py --run e1_main
```

### Before the full run

- **OpenRouter credits.** The key works but the account has 0 USD; C1–C8 return HTTP 402 until
  credits are added.
- **`claude -p` sign-in.** A1–A9 use the Claude account `claude` is signed in to — no API key
  needed. Each call runs from an empty folder with `--setting-sources project`, so user-level
  settings, hooks and memory are not loaded (checked: a tiny prompt drops from 728 to 421 input
  tokens; the remaining ~400 are Claude Code's fixed overhead, the same on every call). Usage
  counts against the account's plan limits. (`--claude-auth api-key` switches to `--bare` with
  `ANTHROPIC_API_KEY`, if ever wanted.)
- **Sandbox.** `--setup-db` clones `api_gateway_erp_v2_research`, runs `docs/research/sql/teardown.sql`
  and applies the current seed files into `erp_e1_sandbox`. The source database is never written.
  (On 2026-12-08 the source still held the old 14-persona seed; the sandbox holds the current
  8-person org that the ground truth uses.)

- **Hung calls and usage limits.** `configs/models.yaml` sets `request_timeout_s: 240`: a
  `claude -p` call that hangs is retried after that. Haiku calls take 5–25 s, so 90 s is enough
  for Haiku-only runs such as the optimisation loops. When the account's usage limit is hit,
  calls fail with `status: provider_error`; those rows are not counted as done, so re-running the
  same `--run` repeats only them (remove them first if the run is to be summarised before that).
- **Long runs.** A background job in the session stops after 2 hours; start the optimisation
  loops with `nohup … &` so they are not cut. Both loops resume from their saved state.

### Grading notes

- GET: rows compared as a multiset; result columns matched to ground-truth columns by value, so
  names and extra columns don't matter; order is not graded. Verified: every val GET item's own
  verification SQL passes.
- PUT / POST: graded on the target rows only. Backend side effects (workflow events, audit rows,
  notifications) are ignored, and tables named under "Side effects" may change. Audit columns
  (`id`, `created_*`, `updated_*`) and `<server …>` placeholders are not graded. The 16 filtered
  POST items are graded partially (`grading: partial`), since their values are described in words.
- Denied items pass only on `-- DENIED`.

## E2 — iterative single-table SQL (report/e2.md)

| File | What it does |
|---|---|
| `run_e2.py` | Runs the E2 agent: per item, `claude -p` turns of one-table queries on the sandbox until a final answer (rows, a write, or `-- DENIED`); one JSON line per item with the whole trajectory; resumable. `--mode oracle` / `deny-all` for grader checks |
| `e2_grade.py` | Parses a turn (query / rows / write / refusal / rejected), enforces the one-table rule, grades final answers with the E1 grader |
| `gen_e1_prompt.py --experiment e2` | Generates the E2 template v₁ from `report/e2_prompt_instruction.md` → `prompts/e2_system_prompt.md` |
| `optimize_e2_prompt.py` | The E1 optimisation loop for E2: revise on train (Opus sees failed trajectories), stop on val |
