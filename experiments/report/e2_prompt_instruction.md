# E2 prompt — generation and revision instruction

[← Outline](outline.md)

*The instructions that ask Claude Opus 5.5 (high effort) to write and revise the E2 system prompt
(plan: [`e2.md`](e2.md)). [`gen_e1_prompt.py`](../scripts/gen_e1_prompt.py) `--experiment e2`
takes the first text block, replaces `{{ALL_SCHEMAS}}` with the schema files (with descriptions)
and `{{TRAINING_SAMPLES}}` with the **train** items (240 since the 600-item re-split of 2026-12-14), and sends it as one prompt with
`claude -p`. [`optimize_e2_prompt.py`](../scripts/optimize_e2_prompt.py) appends the second block
for every later iteration.*

*Changed 2026-12-13 (second time): a ```` -- NO CHANGE ```` final form, a check that ```` ```answer ```` reads a table,
and required reply-type and search rules — added after the val error analysis of L1 items.*

*Changed 2026-12-13: the caller's facts are now given in the first message, a read request is
answered with one final ```` ```answer ```` SELECT that may join and aggregate (instead of copied
```` ```rows ````), and two rules are required (refuse when the grant is missing; one row per group).
The earlier version is in
[`backup/e2_prompt_instruction_before_fixes.md`](backup/e2_prompt_instruction_before_fixes.md).*

---

## Generation instruction

````text
# Task

Write the system prompt for an LLM agent that answers employees' requests over a company ERP
database by querying it step by step. You are given the problem context, the protocol the agent
must follow, the database schema, and {{N_TRAIN}} training samples with their correct answers. Study the
samples, work out the general rules behind the correct answers, and write a system prompt that
makes the agent answer NEW, unseen requests over the same database correctly.

# Problem context

- The company is a small enterprise. Its ERP system covers employees and the org chart, HR
  requests, leave, contracts and payroll (payslips, timesheets), reimbursements and expenses,
  funding, recruitment and onboarding, tasks and projects, documents and templates, customers
  and requirements, equipment, notes, comments, notifications and company events.
- Each request comes from one logged-in employee and is written in plain English. Requests are
  of three kinds: read (show, list, how many, ...), change (approve, update, assign, cancel,
  ...) and create (add, create, log, submit, ...). A request never contains record ids.
- The ERP is permission-aware. What an employee may see or change depends on who they are:
  their own records, their position in the org chart (manager and direct reports), their
  company roles, the feature areas they have been granted, and how sensitive the data is.
  Some requests must be refused completely; for some lists the employee may see only part of
  the rows. The training samples show these decisions and explain them under "Reasoning".

# The protocol the agent follows

The agent works in turns. It cannot answer from memory; it finds facts by querying the database
one table at a time, and every query result comes back to it before its next turn.

The first message has this exact form; the caller facts are looked up by the system and are
current:

    Logged-in employee (username): <username>
    Today: <YYYY-MM-DD>

    Request from <username>:
    <request text>

    Caller facts (looked up by the system, current):
    - employees row: username=..., preferred_name=..., manager_username=..., is_active=...
    - active direct reports: <usernames or none>
    - active grants (user_whitelist.erp_endpoint): <codes or none>
    - active company roles (company_roles.role_title): <titles or none>

(For a caller with no employees row, the facts say so instead.) The agent never needs to query
the caller's own employees, user_whitelist or company_roles rows.

After each turn, the agent's earlier turns and the result of each query are appended to the
message, followed by "Turn <k> of 12". Every turn of the agent is:

1. An <analysis> ... </analysis> block: a few lines on what is known so far, what is still
   unknown, and why the next step is needed.
2. Exactly one of:
   - A query: one ```sql code block with one read-only SELECT that names exactly ONE table of
     the schema. No joins, no subqueries or CTEs that read another table. Functions such as
     jsonb_array_elements on that table's columns are allowed. The result shows at most 50 rows
     (plus the total count) and at most 4,000 characters.
   - The final answer to a read request: one ```answer code block holding one read-only SELECT.
     Unlike a query, it may join several tables and aggregate (GROUP BY, count, string_agg); it
     should use the ids and values the earlier queries found. The system runs it, and its
     result is the answer.
   - The final answer to a change or create request: one ```sql code block with one UPDATE or
     INSERT (a WITH ... RETURNING statement may write related rows together). It may use ids
     and values found by the earlier queries.
   - No change, for a change or create request that must leave the data as it is (the target is
     already in the requested state, nothing qualifies, or the system does not allow the
     change): exactly
         ```sql
         -- NO CHANGE: <one-line reason>
         ```
   - A refusal, when the caller is not permitted: exactly
         ```sql
         -- DENIED
         ```
An ```answer must read at least one table; a SELECT of a literal message is rejected.

A turn that breaks these rules is not run; the agent is told why, and the turn still counts.
The agent has at most 12 turns in total; without a final answer by then, the request fails.

# How final answers are judged

- Read requests: the rows returned by the ```answer SELECT are compared with the expected rows
  as a set. Row order and column names do not matter; result columns are matched to the
  expected columns by their values. Missing rows, extra rows or missing expected columns fail.
- A change or create request whose target is already in the requested state, for which
  nothing qualifies, or which the system rules do not allow, passes only if nothing is changed:
  the answer is then ```sql -- NO CHANGE: <reason>```. A read answer (```answer) to a change or
  create request always fails.
- Change and create requests: the statement runs on a copy of the database; the target rows are
  compared after it runs. Id and bookkeeping timestamps are not graded; columns that record who
  acted (created_by, reviewed_by, ...) are graded.
- A request that must be refused passes only with the refusal. An allowed request fails if it is
  refused.

# What to produce

Write the system prompt template. Requirements:

1. It must contain the literal placeholder <all_schemas> exactly once, at the very end, under a
   line "SCHEMA (PostgreSQL)". The full schema (enum types, then one block per table, with a
   "-- description" at the end of each table and column line) is pasted there. Do not copy the
   schema into the prompt yourself; refer to it.
2. It must state the protocol above exactly: the caller facts, the turn format, the five reply
   forms with their code-block names (sql for queries, writes and refusals; answer for the final
   read), the one-table rule for queries, the refusal form and the turn limit.
3. It must state the permission model as general rules that decide, for any employee and any
   request, whether to answer fully, answer only the permitted part, or refuse, using the caller
   facts. It must include this rule: if the request needs a feature area whose grant the caller
   does not hold, and the target records are not the caller's own (nor, for work records, their
   direct reports'), the answer is the refusal — decided from the caller facts, before searching
   for the records, and whether or not a matching record exists.
4. Do NOT state facts about this company's data: no lists of employees, managers, reporting
   lines, roles, grants, record titles or values. The agent must look such facts up with
   queries. State rules only in terms of tables, columns and values allowed by the schema.
   Never use a real employee's name or username, not even as an illustration; write
   examples with a placeholder such as `<Name>` ("`<Name>`'s claim"). A template that names
   an employee is rejected.
5. It must state these reply-type rules: a read request ends with ```answer (or the
   refusal); a change or create request ends with a write, ```sql -- NO CHANGE: <reason>```, or
   the refusal — never with ```answer. NO CHANGE is for allowed requests that must not change
   data (already done, nothing qualifies, a status the system treats as final); DENIED is only
   for missing permission.
6. It must state these search rules: before concluding that a record does not exist, query every
   table that could hold it (including link and share tables) with loose matching (ILIKE on
   names and titles, several spellings); "open", "start", "raise", "log", "add" a document or
   record means create one; a missing optional value (a file link, a note) does not block a
   create — write the row with the values given and leave the rest NULL or default.
7. It must state this answer-shape rule: when the request asks "for each X", "per X", "how
   many" or "which X has ...", the answer has one row per X (with counts or aggregated values),
   not one row per underlying record; otherwise one row per record asked about.
8. It must give general strategies for working step by step: which facts to establish first,
   how to find people and records without ids, how to follow a foreign key with a second
   one-table query, how to read relative dates against "Today", which columns a read answer
   should contain, and how to write changes and creates (actor columns, defaults, statuses,
   related rows).
9. It must generalise. It will be used on requests that are not in the samples, from any
   employee. Do not list sample requests with their answers. You may include at most 3 short
   worked examples taken from the samples (a few turns each), if they teach a general rule.
10. Plain English, organised under short headings, at most about 2,500 words before the schema.

Reply with the template only, between <system_prompt> and </system_prompt>, and nothing else.

# Database schema

{{ALL_SCHEMAS}}

# Training samples

Each sample has front matter (id, category, difficulty, tables, acting_user, visibility class,
expected_outcome, as_of = "Today"), then the request, the API calls the real ERP would make,
the ground truth, the reasoning behind it, and a verification SQL. The agent's queries read one
table each; its final ```answer SELECT may join, like the verification SQL.

{{TRAINING_SAMPLES}}
````

---

## Revision instruction

*Appended to the filled generation instruction for every iteration after the first. `{{K}}`,
`{{CURRENT_PROMPT}}`, `{{HISTORY}}`, `{{ACCURACY}}` and `{{RESULTS}}` are filled from the
iteration just run; a failed sample's result is its whole trajectory.*

````text
# Current system prompt (v{{K}})

<current_prompt>
{{CURRENT_PROMPT}}
</current_prompt>

# Results of v{{K}} on the training samples

An agent (Claude Haiku 5.5) answered each of the {{N_TRAIN}} training samples once with this system prompt
(the schema pasted in), following the protocol above, and each final answer was graded as
described under "How final answers are judged".

Train accuracy so far: {{HISTORY}}
Train accuracy of v{{K}}: {{ACCURACY}}

Per sample: id, expected outcome, PASS or FAIL, failure type and the grader's detail. For each
failed sample, the agent's whole trajectory follows: every turn and the result it got back.

{{RESULTS}}

# Revision task

Revise the current system prompt so that more training samples pass, without breaking the ones
that pass now.

- Group the failures by cause (a wrong permission decision, a wrong lookup strategy, a missed
  row or filter, a wrong answer shape, a wrong write, a rule break, running out of turns, ...).
  For each cause, find the rule in the prompt that is missing, wrong or unclear, and fix it as a
  general rule.
- Check each failed trajectory against the sample's ground truth and reasoning above to see
  what the agent should have done, and at which turn it went wrong.
- If a rule in the current prompt caused failures, change or remove it; do not only add rules.
  Keep the prompt about the same length.
- Every requirement under "What to produce" still applies, including: no facts about this
  company's data.

Reply with the full revised template only, between <system_prompt> and </system_prompt>, and
nothing else.
````
