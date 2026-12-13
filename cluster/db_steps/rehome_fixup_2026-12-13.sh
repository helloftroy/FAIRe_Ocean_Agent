#!/bin/bash
# Follow-up to rehome_2026-12-12.sh run 2 (explore.md A2k), 2026-12-13.
#   cp cluster/db_steps/rehome_fixup_2026-12-13.sh data/db_steps/pending/
# Runs at the next discovery job start, before the worker.
#
# 1. Four recovery projects merged into STUDY-dde12dccd54e, a JGI GOLD hub
#    flagged not_relevant that lists them as its own (primary) projects:
#    PRJEB1788 (Tara Oceans prokaryote fraction), PRJDB5614 (deep-sea vent
#    chimney), PRJEB26919 (SOLA NW Mediterranean), PRJNA33179 (Antarctic
#    lake). Not exported from there. The hub gives them up (identifiers and
#    the recovery seed records); they are ingested again as their own
#    studies.
# 2. Pass 2 of run 2 left 39 samples in 26 projects without a study; their
#    seeds (run2/pass2/seeds_missing_projects.csv) are ingested and a third
#    pass moves the samples.
# 3. MAP_FAIRE for the affected studies, at the front of the queue.
set -euo pipefail
LABEL=rehome-2026-12-12
AUDIT=cluster/rehome/sample_audit_foreign_2026-12-12.csv
TITLES=cluster/rehome/project_titles_2026-12-12.csv
DROP=cluster/rehome/drop_projects_2026-12-12.csv
RECOVER=cluster/seeds_recover_dropped_2026-12-12.csv
HUB=STUDY-dde12dccd54e
PROJECTS="PRJEB1788 PRJDB5614 PRJEB26919 PRJNA33179"
OUT=data/audits/${LABEL}/run3
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
mkdir -p "${OUT}"
START=$(date -u +"%Y-%m-%d %H:%M:%S")

echo "=== ${HUB} gives up the recovery projects ($(date)) ==="
python - "${DB_FILE}" "${HUB}" ${PROJECTS} <<'EOF'
import sqlite3, sys
from datetime import datetime, timezone
from uuid import uuid4
c = sqlite3.connect(sys.argv[1])
hub, projects = sys.argv[2], sys.argv[3:]
now = datetime.now(timezone.utc).isoformat(sep=" ")
status = c.execute("select marine_relevance_status, title from studies where study_id = ?", (hub,)).fetchone()
print("hub:", hub, status)
if status is None or status[0] != "not_relevant":
    sys.exit("hub is not flagged not_relevant any more: stopping, check by hand")
for p in projects:
    n_id = c.execute("delete from external_identifiers where study_id = ? and identifier_value = ?", (hub, p)).rowcount
    n_seed = c.execute(
        "delete from raw_facts where study_id = ? and fact_type_candidate = 'seed_record' and raw_value like ?",
        (hub, f'%"seed_id":"recover-{p}"%')).rowcount
    c.execute(
        "insert into curation_exclusions (curation_id, level, accession, entity_id, study_id, action, rule, reason, run_label, created_at) "
        "values (?,?,?,?,?,?,?,?,?,?)",
        (f"CURAT-{uuid4().hex[:12]}", "bioproject", p, None, hub, "excluded", "rehome_recover_from_hub",
         "marine project held by a not_relevant GOLD hub; ingested as its own study", "rehome-2026-12-13", now))
    print(f"  {p}: {n_id} identifier rows, {n_seed} seed records removed")
c.commit()
EOF

head -1 "${RECOVER}" > "${OUT}/recover_from_hub.csv"
for p in ${PROJECTS}; do grep "^recover-${p}," "${RECOVER}" >> "${OUT}/recover_from_hub.csv"; done
wc -l "${OUT}/recover_from_hub.csv"

echo "=== ingest seeds ($(date)) ==="
python -m fair_ocean_agent.cli ingest-seeds --primary-only "${OUT}/recover_from_hub.csv"
python -m fair_ocean_agent.cli ingest-seeds --primary-only "data/audits/${LABEL}/run2/pass2/seeds_missing_projects.csv"
python -m fair_ocean_agent.cli enqueue-seed-backfill
python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 3000 where task_type = 'DISCOVER_IDENTIFIERS' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} new DISCOVER_IDENTIFIERS tasks moved to the front")
EOF

echo "=== pass 3 ($(date)) ==="
python scripts/rehome_samples.py --db "${DB_FILE}" --audit "${AUDIT}" --titles "${TITLES}" --drop-projects "${DROP}" \
  --out "${OUT}/pass3" --run-label "${LABEL}" --apply --flag-emptied

echo "=== queue re-mapping ($(date)) ==="
wc -l "${OUT}/pass3/affected_studies.txt"
if [ -s "${OUT}/pass3/affected_studies.txt" ]; then
  python scripts/remap_all.py --label "${LABEL}-fixup" --studies "${OUT}/pass3/affected_studies.txt"
  python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 6000 where task_type = 'MAP_FAIRE' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} MAP_FAIRE tasks moved to the front")
EOF
fi
echo "rehome fixup done: $(date)"
