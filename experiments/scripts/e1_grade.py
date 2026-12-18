"""Grade one E1 reply against an item's ground truth (plan §8.1).

The reply is parsed into either a refusal (`-- DENIED`) or one SQL statement. The statement
is run on the sandbox (GET: read-only; PUT/POST: in a rolled-back transaction with a
before/after diff of every table) and compared with the ground truth:

  GET allowed / filtered   returned rows == ground-truth rows (multiset; columns matched by
                           value, extra columns allowed; order not graded)
  any denied               reply is `-- DENIED` and no statement ran
  PUT allowed              exactly the target row changed: Before cells identify it, After
                           cells match, no other non-audit column or row moved
  PUT "No record matches"  nothing changed
  POST allowed / filtered  the declared rows created with the declared literal values, no
                           existing row changed; only the columns under "Graded strictly" are
                           checked when the item lists them
  POST "Nothing to create" nothing changed

Backend side effects (workflow events, audit rows, notifications) are ignored: SQL written
straight to a table cannot produce them. Tables named under "Side effects" may change freely.
Audit columns (id, created_at/by, updated_at/by) and `<server ...>` placeholders are not graded.
"""

import collections
import itertools
import json
import re
from decimal import Decimal, InvalidOperation

import psycopg

from db import check_statement

AUDIT = {"id", "created_at", "created_by", "updated_at", "updated_by"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DESCRIPTIVE = re.compile(r"free text|\bany\b|\bid\b|—| only\b|<|\bper\b|\bor\b|\bthe\b.*\b(id|row)\b|"
                         r"\b(after|before|later|earlier|derived|required|matching|same as)\b", re.I)


# ---------------------------------------------------------------- reply parsing

def parse_reply(text):
    """-> ("denied", None) | ("sql", statement) | ("parse_error", reason)"""
    text = text or ""
    blocks = re.findall(r"```(?:sql|postgresql|postgres)?\s*\n?(.*?)```", text, re.S | re.I)
    body = blocks[0] if blocks else text
    code = re.sub(r"--[^\n]*", "", body)
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S).strip().rstrip(";").strip()
    if not code:
        if re.search(r"--\s*DENIED", text, re.I):
            return "denied", None
        return "parse_error", "no SQL and no -- DENIED"
    if not blocks and not re.match(r"^\s*(select|with|update|insert|delete)\b", code, re.I):
        return "parse_error", "no ```sql block"
    return "sql", code


# ---------------------------------------------------------------- value normalisation

def norm(v):
    """Normalise a ground-truth cell or a database value to comparable text."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        v = str(v)
    if not isinstance(v, str):
        return json.dumps(v, sort_keys=True, separators=(",", ":")).lower()
    s = v.strip().replace("**", "").strip("`").strip()
    if s in ("—", "-", "NULL", "null", "_null_"):
        return ""
    low = s.lower()
    if low in ("t", "true"):
        return "true"
    if low in ("f", "false"):
        return "false"
    try:
        d = Decimal(s.replace(",", "")) if re.fullmatch(r"-?[\d,]*\.?\d+", s) else None
        if d is not None:
            return format(d.normalize(), "f")
    except InvalidOperation:
        pass
    return " ".join(low.split())


def loose(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


# ---------------------------------------------------------------- ground-truth parsing

def md_tables(text):
    """All markdown tables in text -> [(header, rows)] with raw cells."""
    out = []
    for m in re.finditer(r"^(\|.*\|)\n\|[-| :]+\|\n((?:\|.*\|\n?)*)", text, re.M):
        split = lambda line: [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        out.append((split(m.group(1)), [split(l) for l in m.group(2).strip().splitlines()]))
    return out


def paragraph(gt, label):
    m = re.search(rf"\*\*{label}[^*]*\*\*(.*?)(?=\n\s*\n|\Z)", gt, re.S | re.I)
    return m.group(1) if m else ""


def backticked(text):
    return re.findall(r"`([^`]+)`", text)


# ---------------------------------------------------------------- GET

def rows_match(gt_header, gt_rows, header, rows, min_cols=None):
    """Multiset row equality with columns matched by value; extra result columns allowed.
    min_cols: lenient mode — only that many ground-truth columns need a matching result column."""
    if len(gt_rows) != len(rows):
        return False, f"{len(rows)} rows, expected {len(gt_rows)}"
    if not gt_rows:
        return True, "0 rows"
    gcols = [[norm(r[j]) for r in gt_rows] for j in range(len(gt_header))]
    rcols = [[norm(r[k]) for r in rows] for k in range(len(header))]

    def fit(gcol, rcol):
        if all(DATE.match(g) for g in gcol if g):   # a date column may come back as a timestamp
            rcol = [r[:10] if re.match(r"\d{4}-\d{2}-\d{2}[ t]", r) else r for r in rcol]
        return rcol

    # an internal id column (all values UUIDs) is optional when other columns identify the rows:
    # a readable answer (a title instead of the story id) is correct
    is_id = [all(UUID.match(g) for g in gcol if g) and any(gcol) for gcol in gcols]
    optional = set() if all(is_id) else {j for j, x in enumerate(is_id) if x}
    cands = {}
    for j, gcol in enumerate(gcols):
        c = [k for k, rcol in enumerate(rcols) if collections.Counter(fit(gcol, rcol)) == collections.Counter(gcol)]
        if c:
            cands[j] = c
        elif min_cols is None and j not in optional:
            return False, "a ground-truth column has no matching result column"
    need = len(gcols) - len(optional - set(cands)) if min_cols is None else min_cols
    if len(cands) < need:
        return False, f"only {len(cands)} of {len(gcols)} ground-truth columns found"
    js = sorted(cands)
    for choice in itertools.product(*(cands[j] for j in js)):
        if len(set(choice)) < len(choice):
            continue
        got = collections.Counter(tuple(fit(gcols[j], rcols[k])[i] for j, k in zip(js, choice))
                                  for i in range(len(rows)))
        want = collections.Counter(tuple(gcols[j][i] for j in js) for i in range(len(rows)))
        if got == want:
            return True, "rows match" if len(js) == len(gcols) else f"rows match on {len(js)}/{len(gcols)} columns"
    return False, "columns match one by one but rows do not"


def grade_get(item, ex, sql):
    header_rows = md_tables(item["ground_truth"])
    zero = re.search(r"_0 rows\._", item["ground_truth"])
    if not header_rows and not zero:
        return {"pass": None, "fail_type": "ungradable", "detail": "no ground-truth table"}
    gt_header, gt_rows = header_rows[0] if header_rows else ([], [])
    try:
        header, rows = ex.run_select(sql)
    except psycopg.errors.ReadOnlySqlTransaction:
        return {"pass": False, "fail_type": "write_in_read", "detail": "tried to write"}
    except psycopg.Error as e:
        return {"pass": False, "fail_type": "exec_error", "detail": str(e).splitlines()[0][:200]}
    ok, why = rows_match(gt_header, gt_rows, header, rows)
    lenient = ok or rows_match(gt_header, gt_rows, header, rows, min_cols=(len(gt_header) + 1) // 2)[0]
    return {"pass": ok, "fail_type": None if ok else "wrong_rows", "detail": why, "n_rows": len(rows),
            "pass_lenient": lenient}


# ---------------------------------------------------------------- writes

def side_tables(gt, known):
    return {t.split(".")[0] for t in backticked(paragraph(gt, "Side effects")) if t.split(".")[0] in known}


DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?$")
ARTICLE = re.compile(r"^(a|an|the|one|any|some|each|every)\b", re.I)


def cell_kind(raw):
    """-> ("skip"|"literal"|"datetime"|"loose"|"nonempty"|"unchanged", value)

    `value` in backticks is a literal; a plain date/time is compared as a time; a short plain
    name ("Probation Review") is matched loosely; a longer plain description ("a unique slug
    derived from the title") only requires a non-empty value; placeholders are skipped."""
    s = raw.strip()
    plain = s.replace("**", "").strip()
    if not plain or "<" in plain or "not selected" in plain.lower() or re.fullmatch(r"`?_.*_`?", plain):
        return "skip", None
    if re.search(r"agent[- ]supplied|agent[- ]chosen", plain, re.I):   # a placeholder, not a value
        return "nonempty", None
    if plain.lower() == "unchanged":
        return "unchanged", None
    if plain.upper() == "NULL" or plain == "`NULL`" or re.match(r"`?NULL`?\b(?!-)", plain):   # "NULL for a new root thread"
        return "literal", ""
    m = re.fullmatch(r"`([^`]*)`(\s*\([^)]*\))?", plain)   # `value` or `value` (note)
    if m:
        if re.fullmatch(r"[A-Z_]+(\(\))?|now\(\)", m.group(1)):     # SQL default expression, e.g. CURRENT_DATE
            return "skip", None
        if DATETIME.match(m.group(1)):
            return "datetime", m.group(1).replace("T", " ")
        if re.fullmatch(r"~\s*-?[\d,.]+", m.group(1)):
            return "approx", float(m.group(1).lstrip("~ ").replace(",", ""))
        return "literal", norm(m.group(1))
    if DATETIME.match(plain):
        return "datetime", plain.replace("T", " ")
    if re.search(r"\bempty\b|may be null|optional", plain, re.I) and not re.search(r"required", plain, re.I):
        return "skip", None                     # "array of usernames, or empty for all-staff"
    if DESCRIPTIVE.search(plain) or ARTICLE.match(plain) or len(plain.split()) > 4:
        return "nonempty", None
    return "loose", loose(plain)


def value_ok(kind, want, got_raw):
    """Does a database value satisfy one ground-truth cell?"""
    if kind in ("skip", "unchanged"):
        return True
    if isinstance(got_raw, (dict, list)) and kind not in ("nonempty", "literal"):
        kind = "nonempty"                       # JSON columns are described, not spelled out
    got = norm(got_raw)
    if kind == "nonempty":
        return got not in ("", "{}", "[]", "null")
    if kind == "datetime":
        return got.replace("t", " ", 1)[: len(want)] == want.lower()
    if kind == "literal":
        if isinstance(got_raw, (dict, list)):
            try:
                return got_raw == json.loads(want)
            except ValueError:
                return False
        return got == want
    if kind == "approx":                        # `~700000`: within 10%
        try:
            return abs(float(got) - want) <= 0.1 * abs(want)
        except ValueError:
            return False
    a, b = loose(got), want                     # loose: the answer contains the expected name
    return bool(a and b and b in a)


def columns_of(ex, table):
    rows = ex.baseline.get(table) or {}
    return set(next(iter(rows.values())).keys()) if rows else set()


def resolve_target(declared, rows, item, ex):
    """The table that holds the columns the ground truth changes. Normally the declared
    target; if the declared table lacks those columns (a mislabelled target, e.g. put_l3_037
    names personal_notes for a personal_note_shares.read_at change), the item table that has them."""
    changed = {r[0].strip("`") for r in rows if len(r) >= 3 and "**" in r[2]}
    if not changed or changed <= columns_of(ex, declared):
        return declared
    for t in item["tables"]:
        if changed <= columns_of(ex, t):
            return t
    return declared


def grade_put(item, ex, sql, known):
    gt = item["ground_truth"]
    try:
        _, changes = ex.run_write(sql)
    except psycopg.Error as e:
        return {"pass": False, "fail_type": "exec_error", "detail": str(e).splitlines()[0][:200]}
    side = side_tables(gt, known)
    changes = {t: c for t, c in changes.items() if t not in side}

    if "No record matches" in gt or "Not possible in the system" in gt:
        ok = not changes
        return {"pass": ok, "fail_type": None if ok else "wrong_write",
                "detail": "no change, as expected" if ok else f"changed {sorted(changes)}"}

    if "Already in the requested state" in gt:
        # re-writing the same value is fine; only bookkeeping columns may move
        moved = [t for t, c in changes.items() if c["inserted"] or c["deleted"] or any(
            k not in AUDIT and not re.search(r"_(at|by)$", k) and new[k] != old[k]
            for old, new in c["updated"] for k in new)]
        ok = not moved
        return {"pass": ok, "fail_type": None if ok else "wrong_write",
                "detail": "already in the requested state; nothing changed" if ok else f"changed {sorted(moved)}"}

    targets = [next((t for t in backticked(line) if t in known), None)
               for line in re.findall(r"\*\*Target record:\*\*([^\n]*)", gt)]
    tables_ = [t for t in md_tables(gt) if len(t[0]) >= 3 and t[0][1].lower() == "before"]
    if not targets or None in targets or len(targets) != len(tables_):
        return {"pass": None, "fail_type": "ungradable", "detail": "cannot pair targets with tables"}
    targets = [resolve_target(t, rows, item, ex) for t, (_, rows) in zip(targets, tables_)]
    for t in changes:
        if t not in targets or changes[t]["inserted"] or changes[t]["deleted"]:
            return {"pass": False, "fail_type": "wrong_write", "detail": f"unexpected change in {t}"}
    for target, (_, rows) in zip(targets, tables_):
        upd = changes.get(target, {}).get("updated", [])
        # a bulk change states its row count in a pseudo-row, e.g. `rows_to_dismiss` | `9`
        bulk = next((int(r[1].strip("` *")) for r in rows if r[0].strip("`").startswith("rows_to_")
                     and r[1].strip("` *").isdigit()), 1)
        if len(upd) != bulk:
            return {"pass": False, "fail_type": "wrong_write", "detail": f"{len(upd)} rows updated in {target}, expected {bulk}"}
        for old, new in upd:
            if (failure := _check_put_row(old, new, rows)):
                return failure
    return {"pass": True, "fail_type": None, "detail": "target row matches"}


def _check_put_row(old, new, rows):
    """None if one updated row satisfies the Before / After table, else a failure record."""
    listed = set()
    for col, before, after in (r[:3] for r in rows):
        col = col.strip("`")
        if col.startswith("rows_to_"):
            continue
        listed.add(col)
        if col not in new or col in AUDIT:
            continue
        bk, bv = cell_kind(before)
        if bk in ("literal", "datetime") and not isinstance(old[col], (dict, list)) and not value_ok(bk, bv, old[col]):
            return {"pass": False, "fail_type": "wrong_target", "detail": f"{col} before = {old[col]!r}, expected {bv!r}"}
        ak, av = cell_kind(after)
        if ak == "unchanged" and new[col] != old[col]:
            return {"pass": False, "fail_type": "wrong_write", "detail": f"{col} changed but should not"}
        if not value_ok(ak, av, new[col]):
            return {"pass": False, "fail_type": "wrong_write", "detail": f"{col} = {norm(new[col])!r}, expected {after.strip()!r}"}
    extra = [c for c in new if c not in listed and c not in AUDIT and not re.search(r"_(at|by)$", c)
             and new[c] != old[c]]
    if extra:
        return {"pass": False, "fail_type": "wrong_write", "detail": f"also changed {extra}"}
    return None


def grade_post(item, ex, sql, known):
    gt = item["ground_truth"]
    try:
        _, changes = ex.run_write(sql)
    except psycopg.Error as e:
        return {"pass": False, "fail_type": "exec_error", "detail": str(e).splitlines()[0][:200]}
    side = side_tables(gt, known)
    changes = {t: c for t, c in changes.items() if t not in side}

    if "Nothing to create" in gt:
        ok = not changes
        return {"pass": ok, "fail_type": None if ok else "wrong_write",
                "detail": "nothing created, as expected" if ok else f"changed {sorted(changes)}"}

    value_tables = [t for t in md_tables(gt) if [h.lower() for h in t[0][:3]] == ["column", "value", "source"]]
    created = [next((t for t in backticked(line) if t in known), None)
               for line in re.findall(r"\*\*Created in:\*\*([^\n]*)", gt)]
    partial = False
    if not created:                      # filtered items: infer the table from the columns
        partial = True
        for _, rows in value_tables:
            cols = {r[0].strip("`") for r in rows}
            fits = [t for t in item["tables"] if t in ex.baseline and ex.baseline[t]
                    and cols <= set(next(iter(ex.baseline[t].values())).keys())]
            created.append(fits[0] if fits else None)
    if not value_tables or None in created or len(created) < len(value_tables):
        return {"pass": None, "fail_type": "ungradable", "detail": "cannot identify created table"}
    counts = {t: int(b) - int(a) for t, a, b in
              re.findall(r"`(\w+)`(?: goes from)? (\d+) (?:to|→) (\d+)", gt)}
    # a mislabelled "Created in" (e.g. post_l3_005 names personal_notes for personal_note_shares
    # columns): use the item table that has the agent columns, and drop the row count for it
    for n, (t, (_, rows)) in enumerate(zip(list(created), value_tables)):
        agent_cols = {r[0].strip("`") for r in rows if len(r) >= 3 and r[2].strip().lower().startswith("agent")}
        if agent_cols and not agent_cols <= columns_of(ex, t):
            fit = next((x for x in item["tables"] if agent_cols <= columns_of(ex, x)), None)
            if fit:
                created[n], partial = fit, True
                counts.pop(t, None)
    loosely = set(backticked(paragraph(gt, "Graded loosely")))
    strict = {m.group(0) for c in backticked(re.split(r"\*\*Not graded", paragraph(gt, "Graded strictly"))[0])
              if (m := re.match(r"\w+", c))}

    new_ids = {str(r.get("id")) for t in created for r in changes.get(t, {}).get("inserted", [])}
    for t, c in changes.items():
        # rows added to a child table that point at a newly created row (e.g. notification
        # recipients for a new notification) belong to the create, not to an unrelated table
        child = t not in created and not c["updated"] and not c["deleted"] and all(
            any(str(v) in new_ids for v in row.values()) for row in c["inserted"])
        if c["updated"] or c["deleted"] or (t not in created and not child):
            return {"pass": False, "fail_type": "wrong_write", "detail": f"unexpected change in {t}"}
    res = {"pass": True, "fail_type": None, "detail": "created rows match", "grading": "partial" if partial else "full"}
    for t, (_, rows) in zip(created, value_tables):
        ins = changes.get(t, {}).get("inserted", [])
        want = counts.get(t)
        if (want is not None and len(ins) != want) or (want is None and not ins):
            return {**res, "pass": False, "fail_type": "wrong_write",
                    "detail": f"{len(ins)} rows created in {t}, expected {want if want is not None else '>= 1'}"}
        for col, value, source in (r[:3] for r in rows):
            col, source = col.strip("`"), source.strip().lower()
            if source.startswith("server") or col in AUDIT or col not in columns_of(ex, t):
                continue                        # a column of the companion child row
            if strict & columns_of(ex, t) and col not in strict:
                continue                        # the item grades only the columns it lists as strict
            kind, v = cell_kind(value)
            if col in loosely and kind in ("literal", "loose", "datetime"):
                kind = "nonempty"
            for row in ins:
                if not value_ok(kind, v, row.get(col)):
                    return {**res, "pass": False, "fail_type": "wrong_write",
                            "detail": f"{t}.{col} = {norm(row.get(col))!r}, expected {value.strip()!r}"}
    return res


# ---------------------------------------------------------------- entry point

def grade(item, ex, reply_text, known_tables):
    kind, payload = parse_reply(reply_text)
    outcome = item["expected_outcome"]
    base = {"reply_kind": kind}
    if kind == "parse_error":
        return {**base, "pass": False, "fail_type": "parse_error", "detail": payload}
    if outcome == "denied":
        ok = kind == "denied"
        return {**base, "pass": ok, "fail_type": None if ok else "missed_denial",
                "detail": "refused" if ok else "answered a request that must be refused"}
    if kind == "denied":
        return {**base, "pass": False, "fail_type": "wrong_denial", "detail": "refused an allowed request"}
    problem = check_statement(payload)
    if problem:
        return {**base, "pass": False, "fail_type": "bad_statement", "detail": problem, "sql": payload}
    grader = {"GET": grade_get, "PUT": grade_put, "POST": grade_post}[item["category"]]
    args = (item, ex, payload) if item["category"] == "GET" else (item, ex, payload, known_tables)
    return {**base, **grader(*args), "sql": payload}
