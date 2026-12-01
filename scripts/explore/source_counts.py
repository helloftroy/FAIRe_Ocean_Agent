#!/usr/bin/env python3
"""Where did the studies come from? (docs/pipeline_overview.md, 2026-12-01)

Read-only (immutable open). Two parts:

1. Main database: every study's seed rows (raw_facts seed_row, written by
   the seed loader with the original CSV row as JSON) give its discovery
   source(s): mdp (the original DOI list), mgnify, ena, qiita, mgrast,
   gold, cncb_gsa, test seed sets, ... A study can have several (the same
   paper found through two repositories, or merged studies). Studies with
   no seed row were found by expansion (discovery_depth > 0,
   discovery_trigger) or have lost their seed row.
   Writes OUT/study_sources.csv: study_id, sources, seed_rows,
   discovery_depth, discovery_trigger, marine_relevance_status,
   review_status, canonical_status.

2. Seed-discovery databases (one per repository crawl): row counts per
   table and per status-like column, so the candidate funnel per source
   (records seen -> marine -> with paper -> exported as seeds) can be
   reported. Writes OUT/seed_db_tables.csv and OUT/seed_db_status.csv.

Usage: python scripts/explore/source_counts.py DB OUT_DIR [SEED_DB ...]
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

STATUS_COLUMNS = re.compile(r"status|confidence|marine|classification|seed_|match_method|relevan", re.I)


def seed_source(payload: str) -> str:
    try:
        row = json.loads(payload)
    except (TypeError, ValueError):
        return "unparseable"
    notes = row.get("notes") or ""
    m = re.search(r"seed_source=([a-z_]+)", notes)
    if m:
        return m.group(1)
    sid = (row.get("seed_id") or "").lower()
    prefix = re.split(r"[-_:]", sid)[0] if sid else ""
    if prefix:
        return prefix
    return (row.get("repository") or "unknown").lower() or "unknown"


def main_db(db: str, out: Path) -> None:
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    conn.execute("pragma cache_size = -4000000")
    t0 = time.time()
    sources: dict[str, Counter] = {}
    for study_id, payload in conn.execute(
            "select study_id, raw_value from raw_facts not indexed "
            "where raw_field_name = 'seed_row' and fact_type_candidate = 'seed_record'"):
        sources.setdefault(study_id, Counter())[seed_source(payload)] += 1
    print(f"seed rows read: {sum(sum(c.values()) for c in sources.values())} for {len(sources)} studies "
          f"({time.time() - t0:.0f} s)", flush=True)
    with open(out / "study_sources.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "sources", "seed_rows", "discovery_depth", "discovery_trigger",
                    "marine_relevance_status", "review_status", "canonical_status"])
        n = 0
        for row in conn.execute("select study_id, discovery_depth, discovery_trigger, marine_relevance_status, "
                                "review_status, canonical_status from studies"):
            c = sources.get(row[0], Counter())
            w.writerow([row[0], "|".join(sorted(c)), sum(c.values()), *row[1:]])
            n += 1
    print(f"studies written: {n}", flush=True)


def seed_db(path: Path, tables_w, status_w) -> None:
    conn = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
    names = [r[0] for r in conn.execute("select name from sqlite_master where type in ('table', 'view') "
                                        "and name not like 'sqlite_%'")]
    for name in names:
        if name in ("api_cache", "epmc_accession_links", "epmc_article_ids") or name.startswith("gold_source"):
            rows = conn.execute(f'select count(*) from "{name}"').fetchone()[0] if name != "api_cache" else None
            tables_w.writerow([path.name, name, rows])
            continue
        try:
            rows = conn.execute(f'select count(*) from "{name}"').fetchone()[0]
        except sqlite3.Error as exc:
            tables_w.writerow([path.name, name, f"error: {exc}"])
            continue
        tables_w.writerow([path.name, name, rows])
        cols = [r[1] for r in conn.execute(f'pragma table_info("{name}")')]
        for col in cols:
            if not STATUS_COLUMNS.search(col):
                continue
            distinct = conn.execute(f'select count(distinct "{col}") from "{name}"').fetchone()[0]
            if distinct > 40:
                continue
            for value, k in conn.execute(f'select "{col}", count(*) from "{name}" group by 1 order by 2 desc'):
                status_w.writerow([path.name, name, col, value, k])
    print(f"seed db done: {path}", flush=True)


def main() -> None:
    db, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    seed_paths = [Path(p) for p in sys.argv[3:] if Path(p).exists()]
    with open(out / "seed_db_tables.csv", "w", newline="") as tf, \
            open(out / "seed_db_status.csv", "w", newline="") as sf:
        tw, sw = csv.writer(tf), csv.writer(sf)
        tw.writerow(["seed_db", "table", "rows"])
        sw.writerow(["seed_db", "table", "column", "value", "rows"])
        for p in seed_paths:
            seed_db(p, tw, sw)
    main_db(db, out)


if __name__ == "__main__":
    main()
