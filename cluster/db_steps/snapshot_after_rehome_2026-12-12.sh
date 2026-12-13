#!/bin/bash
# Finish the re-mapping queued by rehome_2026-12-12.sh, then copy the
# database for an interim export while discovery goes on (explore.md A2k).
#   cp cluster/db_steps/snapshot_after_rehome_2026-12-12.sh data/db_steps/pending/
# then cancel and resubmit the discovery job (the step runs at job start,
# before the worker, so nothing writes the database while it copies).
#
# Why a step: the rehome step queued MAP_FAIRE for the affected studies,
# but the seed discovery tasks were created first with the same priority,
# so the worker would run about 7,500 discoveries before the re-mapping.
# Here every pending MAP_FAIRE runs first, then the copy.
#
# Then export the copy (discovery keeps running on the live database):
#   DB_FILE=$(pwd)/data/snapshots/fair_ocean_rehome-2026-12-12.db \
#     bash cluster/run_export_sharded.sh faire_2026-12-rehome
set -euo pipefail
LABEL=rehome-2026-12-12
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
SNAP="data/snapshots/fair_ocean_${LABEL}.db"
[ -f data/db_steps/done/rehome_2026-12-12.sh ] || { echo "rehome_2026-12-12 has not finished: queue this after it" >&2; exit 2; }

echo "=== pending tasks before ($(date)) ==="
python - "${DB_FILE}" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
for t, n in c.execute("select task_type, count(*) from tasks where status in ('pending','retry_pending') group by 1 order by 2 desc"):
    print(f"  {t}: {n:,}")
PY

echo "=== MAP_FAIRE until empty ($(date)) ==="
python -m fair_ocean_agent.cli worker --task-type MAP_FAIRE --until-empty --worker-id "snapshot-${SLURM_JOB_ID:-x}"

echo "=== left after re-mapping ($(date)) ==="
python - "${DB_FILE}" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
print("  MAP_FAIRE pending:", c.execute("select count(*) from tasks where task_type='MAP_FAIRE' and status in ('pending','retry_pending','claimed','running')").fetchone()[0])
print("  MAP_FAIRE set aside:", c.execute("select count(*) from tasks where task_type='MAP_FAIRE' and status='manual_review_required'").fetchone()[0])
PY

mkdir -p data/snapshots
need=$(stat -c %s "${DB_FILE}")
free=$(df --output=avail -B1 data/snapshots | tail -1)
if [ "${free}" -lt $((need + need / 10)) ]; then
  echo "Not enough space for the copy (${need} bytes needed, ${free} free)." >&2
  exit 4
fi
echo "=== copy to ${SNAP} ($(date)) ==="
cp "${DB_FILE}" "${SNAP}.tmp"
mv "${SNAP}.tmp" "${SNAP}"
ls -la "${SNAP}"
echo "snapshot done: $(date)"
