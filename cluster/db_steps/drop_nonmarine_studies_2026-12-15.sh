#!/bin/bash
# Take 97 obviously non-marine studies out before mapping (2026-12-15,
# explore.md A2q): crops and trees, clinical and food surveillance, human,
# farm-animal, insect, soil, wastewater and other engineered studies
# (curation/drop_studies_2026-12-15.csv, each with its reason). Marks them
# not_relevant (export, MAP_FAIRE and remap_all skip them), cancels their
# waiting tasks, and moves any sample also linked to a kept study off them
# (re-homed + unlinked, with exclusion records), so no marine study loses a
# sample. Runs before map_unmapped_2026-12-15.sh (name order).
#   git pull
#   cp cluster/db_steps/drop_nonmarine_studies_2026-12-15.sh data/db_steps/pending/
set -euo pipefail
OUT=data/audits/drop_studies_2026-12-15
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
echo "=== dry run ($(date)) ==="
python scripts/drop_studies.py --db "${DB_FILE}" --studies curation/drop_studies_2026-12-15.csv --out "${OUT}/dryrun"
echo "=== apply ($(date)) ==="
python scripts/drop_studies.py --db "${DB_FILE}" --studies curation/drop_studies_2026-12-15.csv --out "${OUT}" --apply
echo "drop studies done: $(date)"
