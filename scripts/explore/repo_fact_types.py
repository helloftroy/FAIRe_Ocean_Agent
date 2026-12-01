#!/usr/bin/env python3
"""Inventory of raw fact types per source type (explore.md A2c, 2026-11-30).

Why: in the 2026-11-30 export, target_gene and the primer fields are filled
only from paper text and instrument only from repository records, although
ENA runs carry target_gene and many BioSamples carry MIMARKS target_gene /
pcr_primers / target_subfragment attributes. This lists every
(source_type, fact_type_candidate, raw_field_name) with its row and study
counts, plus a few example values, so unmapped repository fields can be
seen. Read-only (immutable open: run only while nothing writes the DB).

Writes OUT_DIR/fact_types.csv:
  source_type, fact_type_candidate, raw_field_name, facts, studies,
  example_min, example_max

Usage: python scripts/explore/repo_fact_types.py [DB] [OUT_DIR]
"""
from __future__ import annotations

import csv
import sqlite3
import sys
import time
from pathlib import Path

db = sys.argv[1] if len(sys.argv) > 1 else "data/fair_ocean.db"
out = Path(sys.argv[2] if len(sys.argv) > 2 else "data/audits/repo_fact_types")
out.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
conn.execute("pragma cache_size = -8000000")

SQL = """
select coalesce(s.source_type, 'no_source') as source_type,
       coalesce(f.fact_type_candidate, '') as fact_type,
       coalesce(f.raw_field_name, '') as raw_field,
       count(*) as facts,
       count(distinct f.study_id) as studies,
       substr(min(f.raw_value), 1, 80) as example_min,
       substr(max(f.raw_value), 1, 80) as example_max
from raw_facts f not indexed
left join sources s on s.source_id = f.source_id
group by 1, 2, 3
order by 1, 4 desc
"""
print("query plan:", " | ".join(r[-1] for r in conn.execute("explain query plan " + SQL)), flush=True)
t0 = time.time()
with open(out / "fact_types.csv", "w", newline="") as h:
    w = csv.writer(h)
    w.writerow(["source_type", "fact_type_candidate", "raw_field_name", "facts", "studies", "example_min", "example_max"])
    n = 0
    for row in conn.execute(SQL):
        w.writerow(row)
        n += 1
print(f"fact_types: {n:,} rows ({time.time() - t0:.0f} s); wrote {out}", flush=True)
