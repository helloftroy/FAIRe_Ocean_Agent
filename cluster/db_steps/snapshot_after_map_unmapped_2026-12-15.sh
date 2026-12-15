#!/bin/bash
# Finish the re-mapping queued by map_unmapped_2026-12-15.sh (and cncb_biosample_load if queued), then copy the
# database for the export and the per-sample audit (explore.md A2p).
#   cp cluster/db_steps/snapshot_after_map_unmapped_2026-12-15.sh data/db_steps/pending/
# Queue it together with map_unmapped_2026-12-15.sh: steps run in name order at
# job start, before the worker, so nothing writes the database while it
# copies. Every pending MAP_FAIRE runs first (with the exclusion guard, so
# re-mapping does not rebuild removed samples), then the copy.
#
# Then export the copy (discovery keeps running on the live database):
#   DB_FILE=$(pwd)/data/snapshots/fair_ocean_mapped-2026-12-15.db \
#     bash cluster/run_export_sharded.sh faire_2026-12-mapped
set -euo pipefail
LABEL=mapped-2026-12-15
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
SNAP="data/snapshots/fair_ocean_${LABEL}.db"
[ -f data/db_steps/done/map_unmapped_2026-12-15.sh ] || { echo "map_unmapped_2026-12-15 has not finished: queue this after it" >&2; exit 2; }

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
