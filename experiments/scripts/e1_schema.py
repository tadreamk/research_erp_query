#!/usr/bin/env python3
"""Build the compact database schema used in the E1 prompt (plan §8.1).

Source: docs/research/schemas/*.md (generated from the live catalog). Kept: columns with
type, nullability and default; primary keys; unique and CHECK constraints (the CHECKs hold
the status vocabularies); foreign keys. Dropped: row counts, indexes, seed-file links,
inbound references, and the four empty librarian_* tables. Enum types (status vocabularies
held in Postgres enums rather than CHECKs) are read from the live catalog and listed first.

Output: one file per table, prompts/schemas/<table>.md, plus prompts/schemas/_enums.md. Each
holds one ```text block; run_e1.py pastes the blocks, enums first, into the <all_schemas>
placeholder of prompts/e1_system_prompt.md. A table or column line may end with
`  -- <description>`; the descriptions are hand-written, and a rebuild keeps them (matched by
table and column name).

Usage:
    python docs/experiments/scripts/e1_schema.py     # writes prompts/schemas/*.md
"""

import re
import subprocess

from common import DB_HOST, DB_SOURCE, DB_USER, PROMPTS, SCHEMAS

OUT = PROMPTS / "schemas"
DESC = re.compile(r"\s+-- (.*)$")

CAST = re.compile(r"::(?:character varying|timestamp with time zone|[a-z_ ]+?)(?:\[\])?(?=[\s,)\]]|$)")


def simplify(sql):
    sql = CAST.sub("", sql)
    sql = re.sub(r"= ANY \(\(ARRAY\[(.*?)\]\)\)", r"IN (\1)", sql)
    sql = re.sub(r"= ANY \(ARRAY\[(.*?)\]\)", r"IN (\1)", sql)
    while True:
        new = re.sub(r"\(\(([^()]*)\)\)", r"(\1)", sql)
        if new == sql:
            return sql
        sql = new


def table_block(path):
    text = path.read_text()
    name = path.stem
    lines = [f"TABLE {name}"]
    cols = re.search(r"^## Columns\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    for row in re.findall(r"^\| `([^`]+)` \| `([^`]+)` \| ([^|]+) \| ([^|]+) \|$", cols.group(1), re.M):
        col, typ, null, default = (c.strip() for c in row)
        typ = typ.replace("character varying", "varchar").replace("timestamp with time zone", "timestamptz")
        parts = [f"  {col} {typ}"]
        if null == "NOT NULL":
            parts.append("NOT NULL")
        if default not in ("—", ""):
            parts.append("DEFAULT " + simplify(default.strip("`")))
        lines.append(" ".join(parts))
    cons = re.search(r"^## Constraints\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if cons:
        for kind, body in re.findall(r"^- \*\*([A-Z ]+)\*\* `[^`]+` — `(.+)`$", cons.group(1), re.M):
            body = simplify(body)
            if kind == "CHECK":
                body = re.sub(r"(?<=[(\s])\((\w+)\)", r"\1", body)  # (status) -> status
                body = simplify(body)
            lines.append("  " + body)
    fks = re.search(r"^## Foreign keys\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if fks:
        for body in re.findall(r"^- `[^`]+` — `FOREIGN KEY (.+?)(?: ON UPDATE| ON DELETE|`)", fks.group(1), re.M):
            lines.append("  FOREIGN KEY " + body)
    return "\n".join(lines)


def enum_block():
    sql = ("SELECT t.typname, string_agg(quote_literal(e.enumlabel), ', ' ORDER BY e.enumsortorder) "
           "FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid GROUP BY 1 ORDER BY 1")
    out = subprocess.run(["psql", "-h", DB_HOST, "-U", DB_USER, "-d", DB_SOURCE, "-tA", "-F", "|", "-c", sql],
                         capture_output=True, text=True, check=True).stdout
    rows = [l.split("|", 1) for l in out.strip().splitlines() if l]
    return "\n".join(["ENUM TYPES"] + [f"  {name}: {labels}" for name, labels in rows])


def read_block(path):
    """The schema text of one prompts/schemas/*.md file: the body of its ```text block."""
    return re.search(r"^```text\n(.*?)\n```$", path.read_text(), re.M | re.S).group(1)


def line_key(line):
    """`TABLE <name>` for a table line, the column name for a column line."""
    return line.strip() if line.startswith("TABLE ") else line.split()[0]


def keep_descriptions(path, block):
    """Re-attach the descriptions of an existing schema file to a freshly built block."""
    if not path.exists():
        return block
    desc = {}
    for line in read_block(path).splitlines():
        m = DESC.search(line)
        if m:
            desc[line_key(line[:m.start()])] = m.group(1)
    return "\n".join(f"{l}  -- {desc[line_key(l)]}" if line_key(l) in desc else l
                     for l in block.splitlines())


def write(name, title, block):
    path = OUT / f"{name}.md"
    block = keep_descriptions(path, block)
    path.write_text(f"# {title}\n\n```text\n{block}\n```\n")
    return block


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    paths = sorted(p for p in SCHEMAS.glob("*.md")
                   if p.stem != "README" and not p.stem.startswith("librarian"))
    blocks = [write("_enums", "Enum types", enum_block())]
    blocks += [write(p.stem, f"`{p.stem}`", table_block(p)) for p in paths]
    stale = {p.stem for p in OUT.glob("*.md")} - {"_enums"} - {p.stem for p in paths}
    for name in sorted(stale):
        print(f"note: prompts/schemas/{name}.md has no table in docs/research/schemas — remove it by hand")
    text = "\n\n".join(blocks)
    print(f"wrote {OUT}: {len(paths)} tables + enums, {len(text):,} chars (~{len(text) // 4:,} tokens)")


if __name__ == "__main__":
    main()
