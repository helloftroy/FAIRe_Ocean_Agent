#!/bin/bash
# Re-home samples filed under the wrong study, and bring back marine
# projects the November curation dropped (explore.md A2j, 2026-12-12).
# Runs inside a discovery job (the database is only writable there):
#   cp cluster/db_steps/rehome_2026-12-12.sh data/db_steps/pending/
# The job has already cd'd to the repo root and activated the environment.
#
# 1. back up the database (SKIP_BACKUP=1 to skip; needs free space = db size)
# 2. pass 1: move samples to existing owner studies; old studies give up the
#    chain identifiers and the projects that have no study yet; samples of
#    431 no-study projects with a clearly non-marine title (nothing watery
#    in title or description; cluster/rehome/drop_projects_2026-12-12.csv)
#    are deleted, or only unlinked when another study links them
# 3. ingest seeds: those projects + 224 dropped marine/freshwater projects
#    (cluster/seeds_recover_dropped_2026-12-12.csv); their discovery tasks
#    go to the front of the queue
# 4. pass 2: move the remaining samples into the new studies; flag emptied
#    studies with a non-marine title not_relevant
# 5. queue MAP_FAIRE for every affected study, at the front of the queue
#    (the discovery worker runs them)
# Run 2 (2026-12-12 evening): run 1 (job 96945) was cancelled during pass 2
# after ~35k moves. Changes since: an index on entities.parent_entity_id
# (alembic f3a8d2c91e07, applied by the job before this step); a cleanup
# before pass 1 (stray bug-chain project identifiers; rehome/recover seed
# records that run 1's ingest joined to a study not owning the project);
# seeds ingested with --primary-only. Safe after run 1: moved samples are
# skipped, the run-1 backup (taken before any change) is kept.
set -euo pipefail
LABEL=rehome-2026-12-12
AUDIT=cluster/rehome/sample_audit_foreign_2026-12-12.csv
TITLES=cluster/rehome/project_titles_2026-12-12.csv
DROP=cluster/rehome/drop_projects_2026-12-12.csv
RECOVER=cluster/seeds_recover_dropped_2026-12-12.csv
OUT=data/audits/${LABEL}/run2
SUPPORTED=cluster/rehome/supported_projects_2026-12-12.csv
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
mkdir -p "${OUT}"
python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); h={r[1] for r in c.execute('pragma index_list(entities)')}; print('index on entities.parent_entity_id:', 'yes' if 'ix_entities_parent_entity_id' in h else 'no, rehome_samples.py creates it')" "${DB_FILE}"
[ -f "${AUDIT}" ] || { echo "missing ${AUDIT}" >&2; exit 2; }

if [ "${SKIP_BACKUP:-0}" != "1" ]; then
  need=$(stat -c %s "${DB_FILE}")
  free=$(df --output=avail -B1 "$(dirname "${DB_FILE}")" | tail -1)
  if [ ! -f "${DB_FILE}.bak-pre-${LABEL}" ] && [ "${free}" -lt $((need + need / 10)) ]; then
    echo "Not enough space for a backup copy (${need} bytes needed, ${free} free)." >&2
    exit 4
  fi
  BAK="${DB_FILE}.bak-pre-${LABEL}"
  if [ -f "${BAK}" ]; then
    # a rerun after an interrupted step: keep the copy from before any change
    echo "=== backup ${BAK} exists from an earlier run; kept ($(date)) ==="
  else
    echo "=== backup to ${BAK} ($(date)) ==="
    cp "${DB_FILE}" "${BAK}.tmp"
    mv "${BAK}.tmp" "${BAK}"
  fi
fi
START=$(date -u +"%Y-%m-%d %H:%M:%S")

echo "=== who holds the projects to recover, before ingest ($(date)) ==="
python - "${DB_FILE}" "${RECOVER}" <<'EOF'
import csv, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
rows = list(csv.DictReader(open(sys.argv[2])))
held = 0
for r in rows:
    h = c.execute("select ei.study_id, s.marine_relevance_status, coalesce(ei.source,'') from external_identifiers ei "
                  "join studies s on s.study_id = ei.study_id where ei.identifier_value = ? and s.canonical_status != 'merged'",
                  (r["bioproject_accession"],)).fetchall()
    if h:
        held += 1
        print(r["bioproject_accession"], h)
print(f"{held} of {len(rows)} projects to recover are already held by a study (the seed will join that study)")
EOF

echo "=== pass 1 ($(date)) ==="
python scripts/rehome_samples.py --db "${DB_FILE}" --audit "${AUDIT}" --titles "${TITLES}" --drop-projects "${DROP}" \
  --out "${OUT}/pass1" --run-label "${LABEL}" --apply --flag-emptied --cleanup "${SUPPORTED}"

echo "=== ingest seeds ($(date)) ==="
python -m fair_ocean_agent.cli ingest-seeds --primary-only "${OUT}/pass1/seeds_missing_projects.csv"
python -m fair_ocean_agent.cli ingest-seeds --primary-only "${RECOVER}"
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
python scripts/rehome_samples.py --db "${DB_FILE}" --audit "${AUDIT}" --titles "${TITLES}" --drop-projects "${DROP}" \
  --out "${OUT}/pass2" --run-label "${LABEL}" --apply --flag-emptied

echo "=== queue re-mapping ($(date)) ==="
sort -u "${OUT}/pass1/affected_studies.txt" "${OUT}/pass2/affected_studies.txt" > "${OUT}/affected_studies.txt"
wc -l "${OUT}/affected_studies.txt"
python scripts/remap_all.py --label "${LABEL}" --studies "${OUT}/affected_studies.txt"
python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 3000 where task_type = 'MAP_FAIRE' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} MAP_FAIRE tasks moved to the front")
EOF
echo "rehome done: $(date)"
