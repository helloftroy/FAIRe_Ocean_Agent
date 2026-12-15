#!/bin/bash
# CNCB BioSample attributes, step 2 of 2 (2026-12-15, explore.md A2m): load
# the pages fetched by cluster/run_cncb_biosample_fetch.sbatch as RawFacts on
# the SAMC sample entities, then re-map their studies at the front of the
# queue. Runs inside a discovery job (the database is only writable there):
#   git pull
#   cp cluster/db_steps/cncb_biosample_load_2026-12-15.sh data/db_steps/pending/
# Only after the fetch job printed "Job finished". Idempotent: samples
# already loaded are skipped (their studies are still re-mapped).
set -euo pipefail
PAGES=data/cncb_biosample/pages.jsonl
OUT=data/cncb_biosample
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
[ -s "${PAGES}" ] || { echo "no ${PAGES}: run cluster/run_cncb_biosample_fetch.sbatch first" >&2; exit 2; }
START=$(date -u +"%Y-%m-%d %H:%M:%S")

echo "=== dry run ($(date)) ==="
python scripts/cncb_biosample_attributes.py load --pages "${PAGES}" --studies-out "${OUT}/affected_studies_dryrun.txt"
echo "=== apply ($(date)) ==="
python scripts/cncb_biosample_attributes.py load --pages "${PAGES}" --studies-out "${OUT}/affected_studies.txt" --apply

echo "=== queue re-mapping ($(date)) ==="
wc -l "${OUT}/affected_studies.txt"
python scripts/remap_all.py --label cncb-biosample-2026-12-15 --studies "${OUT}/affected_studies.txt"
python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 6000 where task_type = 'MAP_FAIRE' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} MAP_FAIRE tasks moved to the front")
EOF
echo "cncb biosample load done: $(date)"
