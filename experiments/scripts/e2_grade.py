"""Parse one E2 agent turn and grade a final answer (report/e2.md).

A turn is an <analysis> block plus one of: a one-table read-only query (```sql SELECT), the
final answer of a read request (```answer with one SELECT that may join and aggregate; the
earlier protocol's ```rows JSON array is still accepted for re-grading old runs), a final write (```sql UPDATE / INSERT), or a refusal (```sql -- DENIED).
Final answers are graded with the E1 grader: a ```rows answer is compared with the ground-truth
rows the way an executed SELECT is, and an ```answer SELECT is run and graded like an E1 GET.
"""

import json
import re

import e1_grade
from db import check_statement

WRITE = re.compile(r"\b(update|insert|delete)\b", re.I)
FROM_CLAUSE = re.compile(r"\bfrom\b(.*?)(?=\b(?:where|group|order|limit|having|union|offset|window)\b|\)|$)", re.I | re.S)
SOURCE = re.compile(r"^\s*(?:lateral\s+|only\s+)?(?:public\.)?\"?([a-z_][a-z0-9_]*)\"?\s*(\()?", re.I)


def strip_literals(sql):
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def tables_read(sql, known):
    """-> (known tables read in FROM clauses, unknown non-function names). Every source of a
    FROM clause counts: comma lists and joins alike."""
    names, unknown = set(), set()
    sql = re.sub(r"\b(?:extract|substring|trim|overlay)\s*\([^()]*\)", "f()", strip_literals(sql), flags=re.I)
    for clause in FROM_CLAUSE.findall(sql):
        for src in re.split(r",|\bjoin\b", clause, flags=re.I):
            m = SOURCE.match(src)
            if not m or m.group(2):                # FROM jsonb_array_elements(...): a function
                continue
            name = m.group(1).lower()
            if name in known:
                names.add(name)
            elif name not in ("lateral", "select", "inner", "left", "right", "full", "cross", "outer", "natural"):
                unknown.add(name)
    return names, unknown


def parse_turn(text, known):
    """-> (kind, payload): ("query", sql) | ("answer", sql) | ("rows", list) | ("write", sql)
    | ("nochange", None) | ("denied", None) | ("invalid", reason)."""
    text = text or ""
    rows = re.findall(r"```rows\s*\n?(.*?)```", text, re.S | re.I)
    answer = re.findall(r"```answer\s*\n?(.*?)```", text, re.S | re.I)
    sql = re.findall(r"```(?:sql|postgresql|postgres)\s*\n?(.*?)```", text, re.S | re.I)
    if len(rows) + len(answer) + len(sql) != 1:
        return "invalid", (f"found {len(rows) + len(answer) + len(sql)} code blocks; "
                           "reply with exactly one ```sql, ```answer or ```rows block")
    if answer:
        kind, stmt = e1_grade.parse_reply(f"```sql\n{answer[0]}```")
        if kind != "sql":
            return "invalid", "the ```answer block must hold one SELECT"
        problem = check_statement(stmt)
        if problem or WRITE.search(strip_literals(stmt)):
            return "invalid", problem or "the ```answer block must be read-only"
        if not tables_read(stmt, known)[0]:
            return "invalid", ("an ```answer must read the database; it is the answer to a read request, not a "
                               "message. For a change or create request with nothing to change, reply "
                               "```sql -- NO CHANGE: <reason>```")
        return "answer", stmt
    if rows:
        try:
            data = json.loads(rows[0])
        except ValueError as e:
            return "invalid", f"the ```rows block is not valid JSON ({e})"
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            return "invalid", "the ```rows block must be a JSON array of objects"
        return "rows", data
    code = re.sub(r"--[^\n]*", "", sql[0]).strip().rstrip(";").strip()
    if not code and re.search(r"--\s*NO CHANGE", sql[0], re.I):
        return "nochange", None
    kind, stmt = e1_grade.parse_reply(f"```sql\n{sql[0]}```")
    if kind == "denied":
        return "denied", None
    if kind == "parse_error":
        return "invalid", stmt
    problem = check_statement(stmt)
    if problem:
        return "invalid", problem
    if WRITE.search(strip_literals(stmt)):
        return "write", stmt
    names, unknown = tables_read(stmt, known)
    if unknown:
        return "invalid", f"unknown table or CTE {sorted(unknown)}; query one schema table, no CTEs"
    if len(names) != 1:
        return "invalid", f"the query reads {len(names)} tables {sorted(names)}; read exactly one table per query"
    return "query", stmt


def rows_to_table(data):
    header = []
    for r in data:
        header += [k for k in r if k not in header]
    return header, [[r.get(k) for k in header] for r in data]


def grade_final(item, ex, kind, payload, known):
    """Grade a final answer with the E1 grader. kind: rows | write | denied."""
    outcome = item["expected_outcome"]
    if outcome == "denied":
        ok = kind == "denied"
        return {"pass": ok, "fail_type": None if ok else "missed_denial",
                "detail": "refused" if ok else "answered a request that must be refused"}
    if kind == "denied":
        return {"pass": False, "fail_type": "wrong_denial", "detail": "refused an allowed request"}
    if item["category"] == "GET":
        if kind == "answer":
            return {**e1_grade.grade_get(item, ex, payload), "sql": payload}
        if kind != "rows":
            return {"pass": False, "fail_type": "wrong_form", "detail": "a read request needs a ```rows or ```answer answer"}
        tables = e1_grade.md_tables(item["ground_truth"])
        if not tables and not re.search(r"_0 rows\._", item["ground_truth"]):
            return {"pass": None, "fail_type": "ungradable", "detail": "no ground-truth table"}
        gt_header, gt_rows = tables[0] if tables else ([], [])
        header, rows = rows_to_table(payload)
        ok, why = e1_grade.rows_match(gt_header, gt_rows, header, rows)
        lenient = ok or e1_grade.rows_match(gt_header, gt_rows, header, rows,
                                            min_cols=(len(gt_header) + 1) // 2)[0]
        return {"pass": ok, "fail_type": None if ok else "wrong_rows", "detail": why,
                "n_rows": len(rows), "pass_lenient": lenient}
    if kind == "nochange":          # graded like a write that changes nothing
        payload = "SELECT 1"
    elif kind != "write":
        return {"pass": False, "fail_type": "wrong_form", "detail": "a change or create request needs a ```sql write"}
    grader = e1_grade.grade_put if item["category"] == "PUT" else e1_grade.grade_post
    return {**grader(item, ex, payload, known), "sql": payload}


def oracle_answer(item, answer_sql=True):
    """Grader check: the ground-truth rows for GET, a refusal for denied items, None otherwise."""
    if item["expected_outcome"] == "denied":
        return "<analysis>oracle</analysis>\n```sql\n-- DENIED\n```"
    if item["category"] == "GET" and answer_sql:
        blocks = re.findall(r"```sql(.*?)```", item["verification_sql"], re.S)
        # end of the first statement: a ";" that ends a line, not one inside a string literal
        stmt = re.split(r";[ \t]*(?:\n|$)", blocks[0].strip())[0].strip() if blocks else ""
        return f"<analysis>oracle</analysis>\n```answer\n{stmt}\n```" if stmt else None
    if item["category"] == "GET":
        tables = e1_grade.md_tables(item["ground_truth"])
        header, rows = tables[0] if tables else ([], [])
        data = [{h: c.strip().strip("`").replace("**", "") for h, c in zip(header, r)} for r in rows]
        return f"<analysis>oracle</analysis>\n```rows\n{json.dumps(data)}\n```"
    return None
