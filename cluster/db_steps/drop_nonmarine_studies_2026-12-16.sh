#!/bin/bash
# Take 707 more non-marine studies out (2026-12-16, screen of every study still costing time,
# explore.md A2r): human genomes and guts, clinical and food surveillance,
# farm-animal, insect, soil, wastewater and other engineered studies
# (curation/drop_studies_2026-12-16.csv, each with its reason). Marks them
# not_relevant (export, MAP_FAIRE and remap_all skip them), cancels their
# waiting tasks, and moves any sample also linked to a kept study off them
# (re-homed + unlinked, with exclusion records), so no marine study loses a
# sample. Runs before the snapshot step (name order).
#   git pull
#   cp cluster/db_steps/drop_nonmarine_studies_2026-12-16.sh data/db_steps/pending/
set -euo pipefail
OUT=data/audits/drop_studies_2026-12-16
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
echo "=== dry run ($(date)) ==="
python scripts/drop_studies.py --db "${DB_FILE}" --studies curation/drop_studies_2026-12-16.csv --out "${OUT}/dryrun"
echo "=== apply ($(date)) ==="
python scripts/drop_studies.py --db "${DB_FILE}" --studies curation/drop_studies_2026-12-16.csv --out "${OUT}" --apply --run-label drop-studies-2026-12-16
echo "drop studies done: $(date)"
