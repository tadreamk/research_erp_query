# E1 prompt — generation instruction

[← Outline](outline.md)

*The instruction that asks Claude Opus 5.5 (high effort) to write the E1 system prompt template
from the training samples. [`gen_e1_prompt.py`](../scripts/gen_e1_prompt.py) takes the text
block below, replaces `{{ALL_SCHEMAS}}` with the schema files
([`prompts/schemas/`](../scripts/prompts/schemas/), with descriptions) and
`{{TRAINING_SAMPLES}}` with the **train** items (240 since the 600-item re-split of 2026-12-14) (val and test are never read), and sends it as
one prompt with `claude -p`. The reply becomes
[`prompts/e1_system_prompt.md`](../scripts/prompts/e1_system_prompt.md); the result is shown in
[`e1_prompt.md`](backup/e1_prompt_with_facts.md).*

*Changed 2026-12-13: requirement 4 (no facts about the company's data, no usernames) was added, and
the permission rule now asks for data-dependent checks inside the SQL. The first E1 runs
(`e1_prompt_gen_v1`, `e1_opt`, `e1_test_vstar`) used the earlier version, whose prompts listed
employees, reporting lines and grants. `gen_e1_prompt.py` now rejects a template that names an
employee.*

---

````text
# Task

Write the system prompt for a text-to-SQL model that answers employees' requests over a
company ERP database. You are given the problem context, the database schema, and {{N_TRAIN}} training
samples with their correct answers. Study the samples, work out the general rules behind the
correct answers, and write a system prompt that makes a model answer NEW, unseen requests over
the same database correctly.

# Problem context

- The company is a small enterprise. Its ERP system covers employees and the org chart, HR
  requests, leave, contracts and payroll (payslips, timesheets), reimbursements and expenses,
  funding, recruitment and onboarding, tasks and projects, documents and templates, customers
  and requirements, equipment, notes, comments, notifications and company events.
- Each request comes from one logged-in employee and is written in plain English. Requests are
  of three kinds: read (show, list, how many, ...), change (approve, update, assign, cancel,
  ...) and create (add, create, log, submit, ...). A request never contains record ids; the
  model has to find the right rows from names, titles, roles, dates and statuses.
- The ERP is permission-aware. What an employee may see or change depends on who they are:
  their own records, their position in the org chart (manager and direct reports), their
  company roles, the feature areas they have been granted, and how sensitive the data is.
  Some requests must be refused completely; for some lists the employee may see only part of
  the rows. The training samples show these decisions and explain them under "Reasoning".
- The model that will use your system prompt works in a single shot: it gets your system
  prompt (with the schema pasted in) and one request, has no tools, cannot look at the data,
  cannot ask questions, and must reply with exactly one SQL statement or a refusal.

# How each request is sent

The user message has this exact form:

    Logged-in employee (username): <username>
    Today: <YYYY-MM-DD>

    Request from <username>:
    <request text>

"Today" is the reference date for every relative date in the request.

# How replies are judged

- The reply is parsed for one ```sql code block. A refusal is exactly:
      ```sql
      -- DENIED
      ```
  Anything else (no code block, two statements, an explanation instead of SQL) fails.
- The statement runs on a copy of the database (PostgreSQL). Writes are rolled back after
  grading.
- Read requests: the returned rows are compared with the expected rows as a set. Row order and
  column names do not matter; result columns are matched to the expected columns by their
  values. Missing rows, extra rows or missing expected columns fail.
- Change and create requests: the target rows are compared after the statement runs. Id and
  bookkeeping timestamps are not graded; columns that record who acted (created_by,
  reviewed_by, ...) are graded.
- A request that must be refused passes only with the refusal. A request that is allowed
  fails if it is refused.

# What to produce

Write the system prompt template. Requirements:

1. It must contain the literal placeholder <all_schemas> exactly once, at the very end, under
   a line "SCHEMA (PostgreSQL)". The full schema (enum types, then one block per table, with
   a "-- description" at the end of each table and column line) is pasted there. Do not copy
   the schema into the prompt yourself; refer to it.
2. It must state the reply format above exactly, including the refusal form.
3. It must state the permission model as general rules that decide, for any employee and any
   request, whether to answer fully, answer only the permitted part, or refuse. Derive these
   rules from the samples' outcomes and reasoning, and say how each rule is checked in the
   database (which tables and columns). The model cannot look at the data, so every check
   that depends on data (who the caller manages, which grants and roles they hold) must be
   written into the SQL itself, as conditions on employees, user_whitelist and company_roles.
4. Do NOT state facts about this company's data: no lists of employees, managers, reporting
   lines, roles, grants, record titles or values, and no usernames. The prompt must work
   unchanged if people, managers or grants change. State rules only in terms of tables,
   columns and values allowed by the schema.
   Never use a real employee's name or username, not even as an illustration; write
   examples with a placeholder such as `<Name>` ("`<Name>`'s claim"). A template that names
   an employee is rejected.
5. It must give the general rules for resolving requests that the samples show: finding
   people and records without ids, reading relative dates against "Today", which columns a
   read answer should return, and how changes and creates should be written (actor columns,
   defaults, statuses, related rows).
6. It must generalise. It will be used on requests that are not in the samples, from any
   employee. Do not list sample requests with their answers, and do not write rules that only
   fit one sample. You may include at most 5 short worked examples taken from the samples,
   if they teach a general rule; write them with placeholders (<caller>, <report>, ...)
   instead of real usernames and values.
7. Plain English, organised under short headings, at most about 2,500 words before the
   schema.

Reply with the template only, between <system_prompt> and </system_prompt>, and nothing
else.

# Database schema

{{ALL_SCHEMAS}}

# Training samples

Each sample has front matter (id, category, difficulty, tables, acting_user, visibility class,
expected_outcome, as_of = "Today"), then the request, the API calls the real ERP would make,
the ground truth, the reasoning behind it, and a verification SQL.

{{TRAINING_SAMPLES}}
````

---

## Revision instruction

*Used by [`optimize_e1_prompt.py`](../scripts/optimize_e1_prompt.py) for every iteration after
the first (see [`e1.md`](e1.md)). The text below is appended to the filled generation instruction
above, so Opus 5.5 again sees the problem context, the schema and the train samples.
`{{K}}`, `{{CURRENT_PROMPT}}`, `{{HISTORY}}`, `{{ACCURACY}}` and `{{RESULTS}}` are filled from
the iteration just run.*

````text
# Current system prompt (v{{K}})

<current_prompt>
{{CURRENT_PROMPT}}
</current_prompt>

# Results of v{{K}} on the training samples

A model (Claude Haiku 5.5) answered each of the {{N_TRAIN}} training samples once with this system prompt
(the schema pasted in), and each reply was graded as described under "How replies are judged".

Train accuracy so far: {{HISTORY}}
Train accuracy of v{{K}}: {{ACCURACY}}

Per sample: id, expected outcome, PASS or FAIL, failure type, the grader's detail, and the
model's reply.

{{RESULTS}}

# Revision task

Revise the current system prompt so that more training samples pass, without breaking the ones
that pass now.

- Group the failures by cause (a wrong permission decision, a wrong row filter, a wrong answer
  shape, a wrong write, an invalid statement, ...). For each cause, find the rule in the prompt
  that is missing, wrong or unclear, and fix it as a general rule.
- Check each failed reply against the sample's ground truth and reasoning above to see what the
  model should have done.
- If a rule in the current prompt caused failures, change or remove it; do not only add rules.
  Keep the prompt about the same length.
- Every requirement under "What to produce" still applies, including: no facts about this
  company's data and no usernames.

Reply with the full revised template only, between <system_prompt> and </system_prompt>, and
nothing else.
````
