#!/usr/bin/env python3
"""Why is the sampleMetadata export slow? (2026-11-30) Read-only, no locking.

Prints the indexes on the tables the per-sample export queries use, then
for each per-sample query (exports/faire.py: _entity_values,
_linked_entity, _alias_entities, _linked_study_ids) SQLite's query plan
and its time on a few real sample entities. A plan that says SCAN (not
SEARCH ... USING INDEX), or a time over ~0.1 s, is the problem.

Usage: python scripts/check_export_query_plans.py [DB]
"""
from __future__ import annotations

import sqlite3
import sys
import time

db = sys.argv[1] if len(sys.argv) > 1 else "data/fair_ocean.db"
conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)

for table in ("standardized_values", "entity_relationships", "entity_studies", "entities"):
    idx = conn.execute(f"pragma index_list({table})").fetchall()
    cols = {name: [c[2] for c in conn.execute(f"pragma index_info({name})")] for _, name, *_ in idx}
    print(f"{table}: " + "; ".join(f"{n}({','.join(c)})" for n, c in cols.items()))
print("sqlite_stat1 present:", bool(conn.execute(
    "select 1 from sqlite_master where name='sqlite_stat1'").fetchone()))

QUERIES = {
    "_entity_values": ("select target_field, standardized_value from standardized_values "
                       "where entity_id = ? and target_schema = 'faire'"),
    "_entity_values (fixed)": ("select target_field, standardized_value from standardized_values "
                               "where entity_id = ? and target_schema || '' = 'faire'"),
    "_linked_entity": ("select e.entity_id from entities e join entity_relationships r on r.to_entity_id = e.entity_id "
                       "where r.from_entity_id = ? and r.relationship_type = 'same_physical_sample_as'"),
    "_alias_entities": ("select e.entity_id from entities e join entity_relationships r on r.from_entity_id = e.entity_id "
                        "where r.to_entity_id = ? and r.relationship_type = 'same_physical_sample_as'"),
    "_linked_study_ids": "select study_id from entity_studies where entity_id = ?",
}
samples = [e for (e,) in conn.execute(
    "select entity_id from entities where entity_level = 'sample' and rowid % 100003 = 7 limit 3")]
print(f"\ntiming on {len(samples)} sample entities")
for name, sql in QUERIES.items():
    plan = " | ".join(r[-1] for r in conn.execute("explain query plan " + sql, ("x",)))
    t0 = time.time()
    for e in samples:
        conn.execute(sql, (e,)).fetchall()
    per = (time.time() - t0) / max(len(samples), 1)
    print(f"\n{name}: {per:.3f} s per sample\n  plan: {plan}")

# Once per study (2026-11-30, host_species fix): sample organisms.
sql = ("select entity_id, raw_value from raw_facts where study_id = ? "
       "and fact_type_candidate = 'organism' and entity_level = 'sample'")
studies = [s for (s,) in conn.execute("select study_id from entities where entity_id in (%s)"
                                      % ",".join("?" * len(samples)), samples)]
plan = " | ".join(r[-1] for r in conn.execute("explain query plan " + sql, ("x",)))
t0 = time.time()
for s in studies:
    conn.execute(sql, (s,)).fetchall()
print(f"\n_sample_organisms: {(time.time() - t0) / max(len(studies), 1):.3f} s per study\n  plan: {plan}")
