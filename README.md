# ERP-Query: A Permission-Aware Benchmark and an Agentic Framework for Answering Natural-Language Questions over Enterprise Databases

Huu-Thanh Nguyen, Chun-Hang Chen and Yi-Da Xu — TadReamk Limited, Hong Kong SAR, China

## Abstract

Large language model (LLM) agents are increasingly expected to fulfil employees' natural-language
requests over enterprise resource planning (ERP) databases, yet whether they can do so correctly
and within organisational access rights remains unclear, because text-to-SQL research has largely
studied read-only, requester-independent questions. The study introduces ERP-Query, a publicly
released benchmark of 600 read, update and creation requests over a 28-table ERP database,
annotated with ten permission-based visibility conditions. It further proposes SQUIRE, an agentic
framework that conditions on the requester's identity, queries one table at a time, retrieves the
relevant schemas at every step and employs an automatically optimised prompt. Evaluated against an
equivalently optimised single-shot baseline across three models and three reasoning-effort levels,
SQUIRE achieved 94.6–96.7% accuracy, compared with 77.5–80.8%. Most of this improvement arose from
requests that must be refused, which the baseline, lacking information about the requester,
answered with empty results, while retrieval preserved accuracy and reduced cost by 37–42% using
one quarter of the schema. The findings indicate that explicit user identity and grounding in
observed data are central to trustworthy natural-language access to ERP systems, and that low-cost
models suffice within a well-designed framework. The study contributes a permission-aware
evaluation resource and deployment guidance.

## Dataset

The ERP-Query benchmark (600 requests, 28-table database, train / val / test = 240 / 120 / 240) is
released at [github.com/tadreamk/erp_benchmark](https://github.com/tadreamk/erp_benchmark).

## Proposal: SQUIRE

<p align="center"><img src="figures/paper_framework_overview_a.png" alt="Overview of SQUIRE" width="67%"></p>

The agent receives the caller's identity facts and the schemas of the most relevant tables, then
queries one table per step, re-retrieving schemas before each step, until it gives the final
answer. The system prompt comes from an automatic optimisation loop.

## Results

<p align="center"><img src="figures/paper_fig_cost_accuracy.png" alt="Cost per request against test accuracy" width="67%"></p>

Cost per request (log scale) against test accuracy for the single-shot baseline, SQUIRE without
retrieval and SQUIRE, each with three Claude 5.5 models (Haiku, Sonnet, Opus) at three
reasoning-effort levels. The dashed line is the Pareto frontier.
