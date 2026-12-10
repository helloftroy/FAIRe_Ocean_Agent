#!/bin/bash
# Read-only diagnosis of discovery tasks that hung (explore.md A2h,
# 2026-12-10). Runs inside a discovery job:
#   cp cluster/db_steps/diagnose_hung_tasks_2026-12-10.sh data/db_steps/pending/
# Jobs 96526 and 96607 both hung in merge_study_into (deduplication.py:116),
# a bulk UPDATE of study_id. This prints, for every task set aside as
# "hung:", its study, that study's identifiers, the studies sharing them,
# and how many rows each of those studies has in the tables the merge
# rewrites, plus the indexes on those tables. Changes nothing.
set -euo pipefail
python - <<'EOF'
import os, sqlite3, time
db = os.environ.get("FAIR_OCEAN_DATABASE_URL", "").replace("sqlite:///", "") or "data/fair_ocean.db"
c = sqlite3.connect(db)
tables = ["entities", "sources", "raw_facts", "standardized_values", "data_assets", "tasks", "validation_results"]
print("Indexes:")
for t in tables:
    print(f"  {t}: {[r[1] for r in c.execute(f'pragma index_list({t})')]}")
hung = c.execute(
    "select task_id, task_type, study_id, attempt_count, last_error from tasks "
    "where last_error like 'hung:%' or (status in ('claimed','running'))"
).fetchall()
print(f"\nHung or in-flight tasks: {len(hung)}")
for task_id, ttype, study_id, attempts, err in hung:
    print(f"\n{task_id} {ttype} study={study_id} attempts={attempts} :: {err}")
    ids = c.execute(
        "select identifier_type, identifier_value from external_identifiers where study_id=?", (study_id,)
    ).fetchall()
    print("  identifiers:", ids)
    related = {study_id}
    for _, value in ids:
        related.update(r[0] for r in c.execute(
            "select study_id from external_identifiers where identifier_value=?", (value,)))
    for s in sorted(related):
        status = c.execute("select canonical_status from studies where study_id=?", (s,)).fetchone()
        counts = {}
        for t in tables:
            t0 = time.time()
            counts[t] = c.execute(f"select count(*) from {t} where study_id=?", (s,)).fetchone()[0]
            counts[t + "_s"] = round(time.time() - t0, 2)
        print(f"  {s} ({status[0] if status else '?'}): " +
              ", ".join(f"{t}={counts[t]:,} ({counts[t + '_s']}s)" for t in tables))
EOF
