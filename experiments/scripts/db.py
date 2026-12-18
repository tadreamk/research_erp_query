"""Database access for E1: sandbox setup, SQL execution, snapshots and diffs.

E1 never touches the source database. `setup_sandbox()` clones it, removes any older seed
with docs/research/sql/teardown.sql and applies the current seed files, so the sandbox holds
exactly the data the ground truth was computed against. Every statement a model writes runs
inside a transaction that is always rolled back, so the sandbox never changes.
"""

import hashlib
import json
import re
import subprocess

import psycopg
from psycopg.adapt import Loader

from common import DB_HOST, DB_SANDBOX, DB_SOURCE, DB_USER, RESEARCH

STATEMENT_TIMEOUT_MS = 10_000
LOCK_TIMEOUT_MS = 5_000
ALLOWED_START = re.compile(r"^\s*(select|with|update|insert|delete)\b", re.I)
FORBIDDEN = re.compile(r"\b(pg_terminate_backend|pg_cancel_backend|pg_sleep|pg_read_file|"
                       r"pg_read_binary_file|pg_ls_dir|lo_import|lo_export|dblink\w*|set_config|"
                       r"pg_advisory\w*|copy)\b", re.I)


class RawText(Loader):
    """Return every value as the server's text output — the same text psql prints, which is
    what the ground-truth tables were generated from."""

    def load(self, data):
        return bytes(data).decode()


def psql(db, *args, check=True):
    return subprocess.run(["psql", "-h", DB_HOST, "-U", DB_USER, "-d", db,
                           "-v", "ON_ERROR_STOP=1", "-q", *args],
                          capture_output=True, text=True, check=check)


def setup_sandbox():
    """(Re)create the sandbox from the source DB and apply the current research seed."""
    psql("postgres", "-c", f'DROP DATABASE IF EXISTS "{DB_SANDBOX}"')
    psql("postgres", "-c", f'CREATE DATABASE "{DB_SANDBOX}" TEMPLATE "{DB_SOURCE}"')
    sql_dir = RESEARCH / "sql"
    psql(DB_SANDBOX, "-f", str(sql_dir / "teardown.sql"))
    for f in sorted(sql_dir.glob("[0-9][0-9][0-9]_*.sql")):
        psql(DB_SANDBOX, "-f", str(f))
    with connect() as conn:
        users = [r[0] for r in conn.execute("SELECT username FROM employees ORDER BY username")]
        return {"employees": users, "fingerprint": fingerprint(conn)}


def connect(db=DB_SANDBOX):
    conn = psycopg.connect(host=DB_HOST, user=DB_USER, dbname=db, autocommit=False)
    for (oid,) in conn.execute("SELECT oid FROM pg_type").fetchall():
        conn.adapters.register_loader(int(oid), RawText)
    conn.rollback()
    return conn


def tables(conn):
    rows = conn.execute("""
        SELECT c.relname,
               array_agg(a.attname ORDER BY array_position(i.indkey::int2[], a.attnum))
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public'
        JOIN pg_index i ON i.indrelid = c.oid AND i.indisprimary
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = ANY(i.indkey)
        WHERE c.relkind = 'r'
        GROUP BY c.relname ORDER BY c.relname""").fetchall()
    return {t: list(pk.strip("{}").split(",")) if isinstance(pk, str) else list(pk) for t, pk in rows}


def snapshot(conn, table_pks):
    """{table: {pk_text: row_dict}} for every public table (583 rows — cheap)."""
    snap = {}
    for t, pk in table_pks.items():
        key = " || '|' || ".join(f'"{c}"::text' for c in pk)
        rows = conn.execute(f'SELECT {key}, row_to_json(x)::text FROM public."{t}" x').fetchall()
        snap[t] = {k: json.loads(v) for k, v in rows}
    return snap


def diff(before, after):
    """{table: {"inserted": [row], "deleted": [row], "updated": [(old, new)]}} for changed tables."""
    out = {}
    for t in after:
        b, a = before.get(t, {}), after[t]
        ins = [a[k] for k in a.keys() - b.keys()]
        dele = [b[k] for k in b.keys() - a.keys()]
        upd = [(b[k], a[k]) for k in a.keys() & b.keys() if a[k] != b[k]]
        if ins or dele or upd:
            out[t] = {"inserted": ins, "deleted": dele, "updated": upd}
    return out


def fingerprint(conn):
    h = hashlib.sha256()
    snap = snapshot(conn, tables(conn))
    for t in sorted(snap):
        for k in sorted(snap[t]):
            h.update(f"{t}|{k}|{json.dumps(snap[t][k], sort_keys=True)}".encode())
    conn.rollback()
    return h.hexdigest()[:16]


def check_statement(sql):
    if not ALLOWED_START.match(sql):
        return "statement must start with SELECT, WITH, UPDATE, INSERT or DELETE"
    if FORBIDDEN.search(sql):
        return "statement uses a forbidden function"
    return None


class Executor:
    """One connection per worker thread."""

    def __init__(self):
        self.conn = connect()
        self.pks = tables(self.conn)
        self.conn.rollback()
        self.baseline = snapshot(self.conn, self.pks)
        self.conn.rollback()

    def _prepare(self, read_only):
        self.conn.execute(f"SET TRANSACTION {'READ ONLY' if read_only else 'READ WRITE'}")
        self.conn.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
        self.conn.execute(f"SET LOCAL lock_timeout = {LOCK_TIMEOUT_MS}")

    def run_select(self, sql):
        """Run in a read-only transaction. Returns (header, rows) as text."""
        try:
            self._prepare(read_only=True)
            cur = self.conn.execute(sql, prepare=True)  # prepare: rejects multiple statements
            header = [d.name for d in cur.description] if cur.description else []
            rows = [list(r) for r in cur.fetchall()] if cur.description else []
            return header, rows
        finally:
            self.conn.rollback()

    def run_write(self, sql):
        """Run in a transaction, snapshot inside it, roll back. Returns (rowcount, diff)."""
        for attempt in range(3):
            try:
                self._prepare(read_only=False)
                cur = self.conn.execute(sql, prepare=True)  # prepare: rejects multiple statements
                rowcount = cur.rowcount
                after = snapshot(self.conn, self.pks)
                return rowcount, diff(self.baseline, after)
            except psycopg.errors.LockNotAvailable:
                if attempt == 2:
                    raise
            finally:
                self.conn.rollback()

    def close(self):
        self.conn.close()
