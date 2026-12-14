#!/bin/bash
# Point every sample at the study that owns its project, over all of its
# links, and keep deleted samples deleted (explore.md A2l, 2026-12-14).
# Runs inside a discovery job (the database is only writable there):
#   git pull   # the job must start on code with the exclusion guard
#   cp cluster/db_steps/relink_2026-12-15.sh data/db_steps/pending/
#   cp cluster/db_steps/snapshot_after_relink_2026-12-15.sh data/db_steps/pending/
# The job has already cd'd to the repo root, activated the environment and
# run alembic upgrade head.
#
# Read-only rehearsal first, on the snapshot (login node):
#   python scripts/relink_samples.py --db data/snapshots/fair_ocean_rehome-2026-12-12.db \
#     --true-projects cluster/relink/true_projects_2026-12-14.csv \
#     --audit cluster/rehome/foreign_after_rehome_2026-12-14.csv \
#     --drop-projects cluster/rehome/drop_projects_2026-12-12.csv \
#     --drop-projects cluster/relink/drop_projects_2026-12-14.csv \
#     --not-owners cluster/relink/not_owners_2026-12-14.csv \
#     --titles cluster/rehome/project_titles_2026-12-12.csv \
#     --out data/audits/relink_plan_2026-12-14
#
# 1. back up the database (SKIP_BACKUP=1 to skip; needs free space = db size)
# 2. pass 1 (scripts/relink_samples.py --apply): re-home foreign samples to
#    the owner of their project, drop every link that is neither owner nor
#    citing paper, delete samples that curation had deleted and that came
#    back, delete non-marine samples with no owner; runs go with samples
# 3. seeds for projects with no owning study (--primary-only); their
#    discovery tasks to the front of the queue
# 4. pass 2: the samples waiting for those seeds move
# 5. MAP_FAIRE for every affected study, at the front of the queue
set -euo pipefail
LABEL=relink-2026-12-14
OUT=data/audits/${LABEL}
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
ARGS=(--true-projects cluster/relink/true_projects_2026-12-14.csv
      --audit cluster/rehome/foreign_after_rehome_2026-12-14.csv
      --drop-projects cluster/rehome/drop_projects_2026-12-12.csv
      --drop-projects cluster/relink/drop_projects_2026-12-14.csv
      --not-owners cluster/relink/not_owners_2026-12-14.csv
      --titles cluster/rehome/project_titles_2026-12-12.csv
      --titles cluster/relink/project_titles_2026-12-14.csv
      --run-label "${LABEL}")
mkdir -p "${OUT}"

# the exclusion guard must be in the code this job runs, or MAP_FAIRE and
# discovery rebuild what this step removes
grep -q "sample_excluded_from_study" src/fair_ocean_agent/extraction/experiment_runs.py || {
  echo "code without the exclusion guard: git pull, then resubmit" >&2; exit 2; }
grep -q "fact_touches_excluded_sample" src/fair_ocean_agent/workflow/handlers.py || {
  echo "code without the exclusion guard: git pull, then resubmit" >&2; exit 2; }
for f in cluster/relink/true_projects_2026-12-14.csv cluster/rehome/foreign_after_rehome_2026-12-14.csv \
         cluster/relink/drop_projects_2026-12-14.csv cluster/relink/not_owners_2026-12-14.csv \
         cluster/relink/project_titles_2026-12-14.csv; do
  [ -f "$f" ] || { echo "missing $f" >&2; exit 2; }
done

if [ "${SKIP_BACKUP:-0}" != "1" ]; then
  BAK="${DB_FILE}.bak-pre-${LABEL}"
  if [ -f "${BAK}" ]; then
    echo "=== backup ${BAK} exists from an earlier run; kept ($(date)) ==="
  else
    need=$(stat -c %s "${DB_FILE}")
    free=$(df --output=avail -B1 "$(dirname "${DB_FILE}")" | tail -1)
    if [ "${free}" -lt $((need + need / 10)) ]; then
      echo "Not enough space for a backup copy (${need} bytes needed, ${free} free)." >&2
      exit 4
    fi
    echo "=== backup to ${BAK} ($(date)) ==="
    cp "${DB_FILE}" "${BAK}.tmp"
    mv "${BAK}.tmp" "${BAK}"
  fi
fi
START=$(date -u +"%Y-%m-%d %H:%M:%S")

echo "=== pass 1 ($(date)) ==="
python scripts/relink_samples.py --db "${DB_FILE}" "${ARGS[@]}" --out "${OUT}/pass1" --apply

echo "=== seeds for projects with no owning study ($(date)) ==="
python -m fair_ocean_agent.cli ingest-seeds --primary-only "${OUT}/pass1/seeds_missing_projects.csv"
python -m fair_ocean_agent.cli enqueue-seed-backfill
python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 3000 where task_type = 'DISCOVER_IDENTIFIERS' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} new DISCOVER_IDENTIFIERS tasks moved to the front")
EOF

echo "=== pass 2 ($(date)) ==="
python scripts/relink_samples.py --db "${DB_FILE}" "${ARGS[@]}" --out "${OUT}/pass2" --apply

echo "=== studies left with no samples ($(date)) ==="
sort -u "${OUT}/pass1/affected_studies.txt" "${OUT}/pass2/affected_studies.txt" > "${OUT}/affected_studies.txt"
wc -l "${OUT}/affected_studies.txt"
python - "${DB_FILE}" "${OUT}/affected_studies.txt" "${OUT}/emptied_studies.csv" <<'EOF'
import csv, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
studies = [s.strip() for s in open(sys.argv[2]) if s.strip()]
rows = []
for s in studies:
    n = c.execute("select count(*) from entity_studies es join entities e on e.entity_id = es.entity_id "
                  "where es.study_id = ? and e.entity_level = 'sample'", (s,)).fetchone()[0]
    if n == 0:
        t = c.execute("select coalesce(title,''), marine_relevance_status from studies where study_id = ?", (s,)).fetchone()
        rows.append((s, *(t or ("", ""))))
with open(sys.argv[3], "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["study_id", "title", "marine_relevance_status"])
    w.writerows(rows)
print(f"{len(rows)} affected studies have no sample left (listed, not flagged) -- {sys.argv[3]}")
EOF

echo "=== queue re-mapping ($(date)) ==="
python scripts/remap_all.py --label "${LABEL}" --studies "${OUT}/affected_studies.txt"
python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 6000 where task_type = 'MAP_FAIRE' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} MAP_FAIRE tasks moved to the front")
EOF
echo "relink done: $(date)"
