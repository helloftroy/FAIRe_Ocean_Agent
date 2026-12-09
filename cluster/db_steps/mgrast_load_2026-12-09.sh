#!/bin/bash
# MG-RAST one-pass load (explore.md A2f, 2026-12-09). Runs inside a
# discovery job: cp cluster/db_steps/mgrast_load_2026-12-09.sh data/db_steps/pending/
# The job has already cd'd to the repo root and activated the environment.
#
# 1. ingest the 101 kept projects as seed studies (each gets its
#    mgrast_project_id); 2. dry run of the sample/run loader; 3. apply only
#    if every project on the keep list matched a study. Both steps are
#    idempotent, so a rerun adds nothing twice.
set -euo pipefail
KEEP=curation/mgrast_keep_2026-12-04.csv
MGRAST_DB="${MGRAST_DB:-data/seed_discovery/mgrast_paper_seeds.sqlite}"
[ -f "${MGRAST_DB}" ] || { echo "MG-RAST database not found: ${MGRAST_DB}" >&2; exit 2; }

echo "=== ingest-seeds ==="
python -m fair_ocean_agent.cli ingest-seeds cluster/seeds_mgrast_2026-12-04.csv

echo "=== dry run ==="
DRY=$(python scripts/apply_mgrast_physicochemical_enrichment.py --mgrast-db "${MGRAST_DB}" \
  --projects "${KEEP}" --runs --enqueue-discovery)
echo "${DRY}"
if ! echo "${DRY}" | grep -q "without a study in the database: 0$"; then
  echo "Some keep-list projects have no study: not applying." >&2
  exit 3
fi

echo "=== apply ==="
python scripts/apply_mgrast_physicochemical_enrichment.py --mgrast-db "${MGRAST_DB}" \
  --projects "${KEEP}" --runs --enqueue-discovery --apply
echo "MG-RAST load done: $(date)"
