#!/usr/bin/env python3
"""Study titles and publication years for the website (2026-12-04).
Read-only; run on the cluster, where the database is.

Writes study_id, title, year (publication year when the study has one in
the database, else empty) for every non-merged study.

Usage: python scripts/site/study_titles.py DB_FILE OUT_CSV
"""
import csv
import sqlite3
import sys

db, out = sys.argv[1:3]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)  # no locking: plain mode=ro fails on the cluster
cols = {r[1] for r in con.execute("pragma table_info(studies)")}
year_col = next((c for c in ("publication_year",) if c in cols), None)
sql = f"select study_id, title, {year_col or 'null'} from studies where canonical_status != 'merged'"
with open(out, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["study_id", "title", "year"])
    n = 0
    for sid, title, year in con.execute(sql):
        w.writerow([sid, (title or "").replace("\n", " ").strip(), year or ""])
        n += 1
print(f"wrote {n:,} studies to {out} (year column: {year_col or 'none'})")
