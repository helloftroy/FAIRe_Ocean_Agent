#!/usr/bin/env python3
"""Why did studies leave the FAIRe export? (2026-12-04: 222 full-text
paper studies were in the 2026-11-30 export but not in 2026-12-04.)

Read-only. For each study in IDS_CSV (study_id,group) prints the export's
skip conditions (exports/faire.py): marine relevance, homed
sample/run entities, entity_studies links, FAIRe standardized values
(study-wide and per assay), active vs rejected raw facts, and its
MAP_FAIRE task history.

Usage: python scripts/explore/why_dropped.py DB_FILE IDS_CSV OUT_CSV
  (IDS_CSV: cluster/dropped_studies_2026-12-04.csv, 222 dropped + 30 kept controls)
"""
import csv
import sqlite3
import sys

db, ids_csv, out_csv = sys.argv[1:4]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)  # no locking: plain mode=ro fails with "locking protocol" on the cluster filesystem
rows = list(csv.DictReader(open(ids_csv, newline="")))
Q = {
    "relevance": "select marine_relevance_status from studies where study_id=?",
    "homed_shareable": "select count(*) from entities where study_id=? and entity_level in ('sample','experiment_run','sequencing_run')",
    "assay_entities": "select count(*) from entities where study_id=? and entity_level='assay'",
    "linked_entities": "select count(*) from entity_studies where study_id=?",
    "sv_study_wide": "select count(*) from standardized_values where study_id=? and target_schema='faire' and entity_id is null",
    "sv_any": "select count(*) from standardized_values where study_id=? and target_schema='faire'",
    "facts_active": "select count(*) from raw_facts where study_id=? and review_status != 'rejected'",
    "facts_rejected": "select count(*) from raw_facts where study_id=? and review_status = 'rejected'",
    "project_accessions": "select count(*) from external_identifiers where study_id=?",
    "map_tasks": "select group_concat(status || '@' || coalesce(completed_at,''), ' ; ') from tasks where study_id=? and task_type='MAP_FAIRE'",
}
cols = ["study_id", "group"] + list(Q)
with open(out_csv, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(cols)
    for n, r in enumerate(rows):
        vals = []
        for name, sql in Q.items():
            try:
                vals.append(con.execute(sql, (r["study_id"],)).fetchone()[0])
            except sqlite3.Error as e:
                vals.append(f"error: {e}")
        w.writerow([r["study_id"], r["group"]] + vals)
        if n < 8 or r["group"] != "dropped" and n % 10 == 0:
            print(dict(zip(cols, [r["study_id"], r["group"]] + vals)))
print("wrote", out_csv)
