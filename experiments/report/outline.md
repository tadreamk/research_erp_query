# Experiment reports — outline

*Reports on the runs in the [experiment plan](../plan/261208_experiment_plan.md). Full result
tables are in [`../results/`](../results/); scripts are in [`../scripts/`](../scripts/README.md).*

---

## E1 — single-shot text-to-SQL

| Report | What it covers | Last modified |
|---|---|---|
| [`e3.md`](e3.md) | Retrieved table schemas instead of all: weighted semantic + BM25 fusion, retrieved every turn with a lookup turn — matches the full schema on test (94.6–96.7% across 9 configurations, Δ −1.2 to +3.3) with about 7 of 28 tables, at 2–3× the cost because the schemas are not cached | 2026-12-16 |
| [`e2.md`](e2.md) | Plan and results: iterative single-table SQL agent with caller facts on the 600-item benchmark — v* = v3; test 91–97% across 9 configurations; +13 to +18 points over E1 item by item, mostly on refusals | 2026-12-15 |
| [`e2_prompt_v_star.md`](e2_prompt_v_star.md) | The E2 agent system prompt used as v*: v3 (tied with v5 on the final val items; tie goes to the earlier version) | 2026-12-15 |
| [`data_splits.md`](data_splits.md) | The train / val / test split — 2:1:2 (240 / 120 / 240) over the 600-item set: how it was made, what each split contains, what each is used for | 2026-12-14 |
| [`e2_prompt_instruction.md`](e2_prompt_instruction.md) | The instructions (problem context, agent protocol, schema, 240 train samples; revision with failed trajectories) that Opus 5.5 turns into the E2 agent prompt; examples must use placeholder names | 2026-12-14 |
| [`e1.md`](e1.md) | Plan and results of the E1 prompt loop; §7 (2026-12-16): E1 + caller facts (R1), v* = v7, test 91.7 / 90.4 / 89.2% (Haiku / Sonnet / Opus low), +10 to +14 over E1, nearly all on refusals; re-run on the 600-item benchmark — v* = v8, val 76.7%; test 77.5–80.8% across 9 configurations, refusals only 33–35% (no caller facts) | 2026-12-15 |
| [`e1_prompt_instruction.md`](e1_prompt_instruction.md) | The instruction (problem context + schema + 240 train samples; placeholder names in examples) that Claude Opus 5.5 turns into the E1 system prompt template | 2026-12-11 12:26 |

*Earlier versions of replaced reports are kept in [`backup/`](backup/). The E1 result reports and every run from before the 2026-12-14 table cut are there with the suffix `_before_table_cut_261214`; E1 has not been re-run on the new benchmark.*
