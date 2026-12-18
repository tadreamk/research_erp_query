"""Shared paths, settings and item loading for the experiment scripts."""

import json
import os
import pathlib
import re

SCRIPTS = pathlib.Path(__file__).resolve().parent
REPO = SCRIPTS.parents[2]
RESEARCH = REPO / "docs" / "research"
QUERIES = RESEARCH / "user_queries"
SCHEMAS = RESEARCH / "schemas"
SPLITS = QUERIES / "splits.json"
PROMPTS = SCRIPTS / "prompts"
CONFIGS = SCRIPTS / "configs"
RUNS = REPO / "docs" / "experiments" / "runs"
RESULTS = REPO / "docs" / "experiments" / "results"

# The database the ground truth was computed against (same as validate.py).
DB_HOST = os.environ.get("E1_DB_HOST", "127.0.0.1")
DB_USER = os.environ.get("E1_DB_USER", "alan")
DB_SOURCE = os.environ.get("E1_DB_SOURCE", "api_gateway_erp_v2_research")
# A private copy that E1 runs against; every write is rolled back, so it never changes.
DB_SANDBOX = os.environ.get("E1_DB_SANDBOX", "erp_e1_sandbox")


def load_env():
    """Read KEY=value lines from the repo-root .env into os.environ (existing vars win)."""
    path = REPO / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def section(body, name):
    m = re.search(rf"^## {re.escape(name)}\s*$(.*?)(?=^## |\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else None


def load_item(path):
    """Parse one query file into a dict: front matter + the sections the harness needs."""
    path = pathlib.Path(path)
    _, fm, body = path.read_text().split("---", 2)
    meta = {}
    for line in fm.strip().splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.split("#")[0].strip()
        if v.startswith("[") and v.endswith("]"):
            v = [t.strip() for t in v[1:-1].split(",") if t.strip()]
        meta[k.strip()] = v
    meta["path"] = str(path.relative_to(REPO))
    meta["query"] = section(body, "Query") or ""
    meta["ground_truth"] = section(body, "Ground truth") or ""
    meta["verification_sql"] = section(body, "Verification SQL") or ""
    meta["category"] = meta["category"].upper()
    meta["difficulty"] = meta["difficulty"].upper()
    return meta


def load_items():
    return {it["id"]: it for it in map(load_item, sorted(QUERIES.glob("*/*/*.md")))}


def load_split(name):
    splits = json.loads(SPLITS.read_text())
    return splits["splits"][name]
