#!/usr/bin/env python3
"""E3.0 — retrieval-only study: which tables does each request need? (report/e3.md §4.1)

Builds one document per table for three growing pools, ranks the tables for each of the 600
requests with four retrievers, and scores the ranking against the request's gold tables
(`tables:` front matter). No agent call is made.

Pools (each a superset of the last):
    P0  the 28 benchmark tables          prompts/schemas/*.md
    P1  + the 33 dropped ERP tables      prompts/backup/before_table_cut_261214/schemas/*.md
    P2  + the tables of the other local TadReamk app databases (schema text generated from the
        catalog in the same layout, but with no hand-written descriptions)

Document variants:
    D1  the table's whole schema block (table line, columns, keys) with its descriptions
    D2  one document per column (table name + column line); a table scores by its best column

Retrievers: semantic (TadReamk embedding service, input_type document/query, 1024 dims),
BM25 (local), RRF fusion (1/(60+rank), summed), weighted fusion (alpha*cos + (1-alpha)*bm25,
each min-max normalised per request). Vectors are cached in runs/e3_index/.

Usage (from the repo root; needs EMB_API_KEY):
    python docs/experiments/scripts/e3_retrieval.py            # all pools, writes runs/e3_retrieval/
"""

import collections
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time

import httpx
import numpy as np
from nltk.stem import PorterStemmer

from common import PROMPTS, RUNS, load_items, load_split

EMB_URL = "https://api-emb.tr-dev.work/v1/embeddings"
DIMS = 1024
INSTRUCTION = "Given a user request to a company ERP system, retrieve the database tables needed to answer it"
INDEX = RUNS / "e3_index"
OUT = RUNS / "e3_retrieval"
DROPPED = PROMPTS / "backup" / "before_table_cut_261214" / "schemas"
OTHER_DBS = ["api_chatbot", "api_gateway_amazing_grace_v2", "api_gateway_main_website", "api_slides",
             "api_gateway_tadreamk_eye", "api_gateway_trademark_trading", "api_gateway_lace_material",
             "api_gateway_annotation", "api_gateway_business_card_v2"]
KS = range(1, 11)
STOP = set("a an the of to in on for and or is are was were be been do does did what which who whom how "
           "this that these those it its at by with from as any all each per can could should would "
           "please i me we us you there their them have has had not no than then so".split())


# ---------------------------------------------------------------- table documents

def schema_block(path):
    """The ```text block of a prompts/schemas/<table>.md file."""
    m = re.search(r"```text\n(.*?)\n```", path.read_text(), re.S)
    return m.group(1) if m else ""


def catalog_tables(db):
    """{table: block} for a database without hand-written descriptions, in the same layout."""
    sql = ("SELECT c.table_name, string_agg(c.column_name || ' ' || c.data_type, E'\\n  ' ORDER BY c.ordinal_position) "
           "FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name) "
           "WHERE c.table_schema='public' AND t.table_type='BASE TABLE' GROUP BY 1 ORDER BY 1")
    r = subprocess.run(["psql", "-d", db, "-AtF", "\t", "-c", sql], capture_output=True, text=True)
    out = {}
    for line in r.stdout.strip().splitlines():
        if "\t" in line:
            name, cols = line.split("\t", 1)
            out[f"{db}.{name}"] = f"TABLE {name}\n  {cols}"
    return out


def pools():
    p0 = {p.stem: schema_block(p) for p in sorted(PROMPTS.glob("schemas/*.md")) if p.stem != "_enums"}
    p1 = dict(p0)
    for p in sorted(DROPPED.glob("*.md")):
        if p.stem != "_enums" and p.stem not in p1:
            p1[p.stem] = schema_block(p)
    p2 = dict(p1)
    for db in OTHER_DBS:
        for name, block in catalog_tables(db).items():
            if not name.split(".", 1)[1].startswith("librarian"):
                p2[name] = block
    return {"P0": p0, "P1": p1, "P2": p2}


def column_docs(name, block):
    """D2: one document per column line, prefixed with the table name and its description."""
    lines = block.splitlines()
    head = lines[0] if lines else name
    return [f"{head}\n{l.strip()}" for l in lines[1:]
            if l.strip() and not re.match(r"\s*(PRIMARY KEY|UNIQUE|CHECK|FOREIGN KEY)", l)] or [head]


# ---------------------------------------------------------------- embeddings (cached)

def embed(texts, input_type):
    key = os.environ.get("EMB_API_KEY")
    if not key:
        sys.exit("EMB_API_KEY is not set")
    INDEX.mkdir(parents=True, exist_ok=True)
    cache_file = INDEX / f"cache_{input_type}.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    h = lambda t: hashlib.sha1(t.encode()).hexdigest()
    todo = [t for t in dict.fromkeys(texts) if h(t) not in cache]
    for i in range(0, len(todo), 32):
        batch = todo[i:i + 32]
        body = {"input": batch, "input_type": input_type, "dimensions": DIMS}
        if input_type == "query":
            body["instruction"] = INSTRUCTION
        for attempt in range(5):
            r = httpx.post(EMB_URL, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=120)
            if r.status_code == 200:
                break
            time.sleep(5 * (attempt + 1))
        r.raise_for_status()
        for d in r.json()["data"]:
            cache[h(batch[d["index"]])] = d["embedding"]
        cache_file.write_text(json.dumps(cache))
        print(f"  embedded {min(i + 32, len(todo))}/{len(todo)} {input_type}", flush=True)
    return np.array([cache[h(t)] for t in texts], dtype=np.float64)


# ---------------------------------------------------------------- BM25

_stem = PorterStemmer().stem


def tokens(text):
    out = []
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_]*", text):
        parts = [p for p in re.split(r"_|(?<=[a-z])(?=[A-Z])", word) if p]
        for p in parts + ([word] if len(parts) > 1 else []):
            p = p.lower()
            if p not in STOP and len(p) > 1:
                out.append(_stem(p))
    return out


class BM25:
    def __init__(self, docs, k1=1.2, b=0.75):
        self.docs = [collections.Counter(tokens(d)) for d in docs]
        self.len = [sum(c.values()) for c in self.docs]
        self.avg = sum(self.len) / len(self.len)
        df = collections.Counter(t for c in self.docs for t in c)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query):
        q = tokens(query)
        out = np.zeros(len(self.docs))
        for i, c in enumerate(self.docs):
            s = 0.0
            for t in q:
                f = c.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            out[i] = s
        return out


# ---------------------------------------------------------------- ranking and metrics

def minmax(x):
    lo, hi = x.min(), x.max()
    return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)


def rrf(*score_lists):
    total = np.zeros(len(score_lists[0]))
    for s in score_lists:
        ranks = np.empty(len(s))
        ranks[np.argsort(-s)] = np.arange(1, len(s) + 1)
        total += 1.0 / (60 + ranks)
    return total


def metrics(rankings, items):
    """Recall@k and full coverage@k per split and level, from {item_id: [table, ...]}."""
    rows = collections.defaultdict(lambda: collections.defaultdict(list))
    for iid, ranked in rankings.items():
        it = items[iid]
        gold = set(it["tables"])
        for k in KS:
            top = set(ranked[:k])
            for key in ("all", it["split"], f'{it["split"]}/{it["difficulty"]}'):
                rows[key][f"recall@{k}"].append(len(gold & top) / len(gold))
                rows[key][f"cover@{k}"].append(gold <= top)
        for key in ("all", it["split"]):
            if "employees" in gold:
                rows[key]["employees_rank"].append(ranked.index("employees") + 1)
    return {key: {m: round(100 * float(np.mean(v)), 1) if not m.endswith("rank") else float(np.median(v))
                  for m, v in ms.items()} for key, ms in rows.items()}


def main():
    items = load_items()
    split_of = {i: s for s in ("train", "val", "test") for i in load_split(s)}
    for iid, it in items.items():
        it["split"] = split_of[iid]
    ids = sorted(items)
    q_vec = embed([items[i]["query"] for i in ids], "query")
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {}
    for pool_name, docs in pools().items():
        names = list(docs)
        print(f"{pool_name}: {len(names)} tables", flush=True)
        d1_vec = embed([docs[n] for n in names], "document")
        col_owner, col_texts = [], []
        for j, n in enumerate(names):
            for c in column_docs(n, docs[n]):
                col_owner.append(j)
                col_texts.append(c)
        d2_vec = embed(col_texts, "document")
        bm25 = BM25([docs[n] for n in names])
        owner = np.array(col_owner)
        per = {}
        for qi, iid in enumerate(ids):
            q = items[iid]["query"]
            sem1 = d1_vec @ q_vec[qi]
            col = d2_vec @ q_vec[qi]
            sem2 = np.full(len(names), -1.0)
            np.maximum.at(sem2, owner, col)
            kw = bm25.scores(q)
            scores = {"sem_D1": sem1, "sem_D2": sem2, "bm25": kw,
                      "rrf_D1": rrf(sem1, kw), "rrf_D2": rrf(sem2, kw)}
            for a in (0.3, 0.5, 0.7):
                scores[f"w{a}_D1"] = a * minmax(sem1) + (1 - a) * minmax(kw)
            for r, s in scores.items():
                per.setdefault(r, {})[iid] = [names[j] for j in np.argsort(-s)]
        summary[pool_name] = {r: metrics(rk, items) for r, rk in per.items()}
        with open(OUT / f"{pool_name}_rankings.jsonl", "w") as f:
            for r, rk in per.items():
                for iid, ranked in rk.items():
                    f.write(json.dumps({"retriever": r, "item_id": iid, "top10": ranked[:10]}) + "\n")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1))
    for pool_name, by_r in summary.items():
        print(f"\n== {pool_name} (train) — cover@3 / cover@5 / cover@8 · recall@5 · median rank of employees")
        for r, m in by_r.items():
            t = m["train"]
            print(f"  {r:8} {t['cover@3']:5} {t['cover@5']:5} {t['cover@8']:5} · {t['recall@5']:5} · {t.get('employees_rank')}")


if __name__ == "__main__":
    main()
