#!/usr/bin/env python3
"""Where does each detail come from: the repository record, the paper, or
both? (explore.md A2, 2026-11-30). Read-only, no locking (opens the
database immutable: run only while nothing writes it).

Writes OUT_DIR/:
  value_sources.csv     study_id, target_field, source, values
      every present FAIRe standardized value (not missing / not applicable /
      not found), followed through standardized_value_evidence to its raw
      facts. source = the raw fact's sources.source_type (repository_api,
      article_fulltext, supplement, publication_api, ...), else
      "support:<raw fact support_type>" when the fact has no source row,
      else "no_evidence". One value with evidence from two source types
      counts once under each.
  library_strategy.csv  study_id, library_strategy, runs  (ENA run records)
Classification into repository / paper / both is done afterwards, locally
(scripts/explore/plot_detail_sources.py).

Usage: python scripts/explore/detail_sources.py [DB] [OUT_DIR]
"""
from __future__ import annotations

import csv
import sqlite3
import sys
import time
from pathlib import Path

db = sys.argv[1] if len(sys.argv) > 1 else "data/fair_ocean.db"
out = Path(sys.argv[2] if len(sys.argv) > 2 else "data/audits/detail_sources")
out.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
conn.execute("pragma cache_size = -8000000")

t0 = time.time()
strategy = conn.execute(
    "select study_id, raw_value, count(*) from raw_facts "
    "where fact_type_candidate = 'library_strategy' group by study_id, raw_value").fetchall()
with open(out / "library_strategy.csv", "w", newline="") as h:
    w = csv.writer(h)
    w.writerow(["study_id", "library_strategy", "runs"])
    w.writerows(strategy)
print(f"library_strategy: {len(strategy):,} rows ({time.time() - t0:.0f} s)", flush=True)

# `|| ''` keeps SQLite off the (target_schema, study_id, target_field) index,
# which every row matches on its first column (see exports/faire.py).
SQL = """
select sv.study_id, sv.target_field,
       coalesce(s.source_type, 'support:' || f.support_type, 'no_evidence') as source,
       count(*)
from standardized_values sv not indexed
left join standardized_value_evidence e on e.standardized_value_id = sv.standardized_value_id
left join raw_facts f on f.fact_id = e.fact_id
left join sources s on s.source_id = f.source_id
where sv.target_schema || '' = 'faire'
  and sv.standardized_value is not null
  and trim(sv.standardized_value) != ''
  and lower(sv.standardized_value) not like 'missing%'
  and lower(sv.standardized_value) not like 'not applicable%'
  and lower(sv.standardized_value) not in ('not found', 'not provided', 'not collected')
group by sv.study_id, sv.target_field, source
"""
print("query plan:", " | ".join(r[-1] for r in conn.execute("explain query plan " + SQL)), flush=True)
t0 = time.time()
n = 0
with open(out / "value_sources.csv", "w", newline="") as h:
    w = csv.writer(h)
    w.writerow(["study_id", "target_field", "source", "values"])
    for row in conn.execute(SQL):
        w.writerow(row)
        n += 1
print(f"value_sources: {n:,} rows ({time.time() - t0:.0f} s); wrote {out}", flush=True)
