# Data splits — train, val and test

[← Outline](outline.md)

*Brief report, updated 2026-12-14. The 600 benchmark requests in
[`docs/research/user_queries/`](../../research/user_queries/README.md) are split into train, val
and test by [`make_split.py`](../scripts/make_split.py) (seed `20261208`) and stored in
`docs/research/user_queries/splits.json`.*

*Re-split on 2026-12-14 for the new query set. The dataset was cut to 28 core tables and the
set rebuilt at L1 : L2 : L3 = 5 : 3 : 2 (100 / 60 / 40 per category, 600 items), so the old
split no longer applied: 246 of its 450 ids are gone. The ratio stays **2:1:2 (240 / 120 / 240)**.
The 450-item split and its report are kept in
[`backup/splits_2-1-2_450.json`](backup/splits_2-1-2_450.json) and
[`backup/data_splits_2-1-2_450.md`](backup/data_splits_2-1-2_450.md); the first (1:1:3) split
in [`backup/splits_1-1-3.json`](backup/splits_1-1-3.json) and
[`backup/data_splits_1-1-3.md`](backup/data_splits_1-1-3.md).*

---

## 1. How the split was made

- **Stratified** on category × difficulty, 2:1:2 inside every one of the 9 buckets
  (GET / PUT / POST × L1 / L2 / L3): 40 / 20 / 40 items at L1, 24 / 12 / 24 at L2 and
  16 / 8 / 16 at L3 (40% / 20% / 40%).
- **Rarer outcomes first:** inside a bucket, denied and filtered items are dealt out before allowed
  ones, so every split gets its share of refusals and partly-allowed requests.
- **Matched pairs kept together:** the 26 pairs of items with the same request text (asked by
  different employees, with different outcomes) always fall in the same split.

---

## 2. What each split contains

| | Train | Val | Test |
|---|---:|---:|---:|
| Items | 240 | 120 | 240 |
| GET / PUT / POST | 80 / 80 / 80 | 40 / 40 / 40 | 80 / 80 / 80 |
| L1 / L2 / L3 | 120 / 72 / 48 | 60 / 36 / 24 | 120 / 72 / 48 |
| Allowed / denied / filtered | 183 / 48 / 9 | 91 / 25 / 4 | 183 / 48 / 9 |
| Refuse-everything floor | 20.0% | 20.8% | 20.0% |
| Visibility V1 (self) / V6 (role override) / V7 (domain) | 20 / 84 / 70 | 11 / 40 / 36 | 18 / 89 / 70 |
| Other visibility conditions (V2–V5, V8–V10) | 66 (7–12 each) | 33 (3–7 each) | 63 (7–12 each) |
| Tables per item (mean) | 1.93 | 1.94 | 1.92 |
| Distinct tables touched | 28 | 28 | 28 |
| Most frequent caller | charles (65) | charles (34) | charles (61) |
| "Nothing to do" items | 22 | 8 | 21 |

The splits are balanced on category, difficulty and outcome by design. Val has 120 items
(confidence intervals about ±9 points) and test 240 (about ±6 points). Tables per item fell
from about 2.4 because half of the set is now L1.

---

## 3. What each split is used for

| Split | Role |
|---|---|
| **Train** | Learning material: the samples (with ground truth and reasoning) that Opus 5.5 turns into a system prompt, and the results it revises the prompt from |
| **Val** | Selection: decides when the optimisation loop stops and which prompt version is kept (v*). Because val chooses v*, val accuracy is slightly optimistic |
| **Test** | Final, unbiased evaluation, once per frozen prompt |

**Rules kept:** no split's samples are shown to the answering model; Opus sees train samples
only; val enters the loops as one accuracy number per iteration; test is touched only after a
prompt is frozen.

**Consequence of the re-split.** Every prompt built so far (E1 v* with and without facts, E2 v1
and v2) was written from the 450-item set's train items and chosen on its val items, over 61
tables. None of them can be evaluated on the new test split: they describe tables that no longer
exist and were selected on items that are now gone or moved. They have to be regenerated from
the new train split and re-selected on the new val split. Earlier results stay valid for the
set and split they were run on.

**One earlier exception:** a pipeline smoke check on 2026-12-11 ran one item of the first test
split (`post_l1_001`) once with Haiku. Nothing was changed because of it.
