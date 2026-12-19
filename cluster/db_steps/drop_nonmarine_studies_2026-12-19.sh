#!/bin/bash
# Take 103 more non-marine studies out (2026-12-19, title screen of the
# mapped export with ENA titles, explore.md A2s): crop and plant genomics,
# terrestrial animals, human and lab-mammal studies, lab strains, soil,
# culture-collection catalogues (GCM 10K), and non-marine JGI GOLD hub
# records (curation/drop_studies_2026-12-19.csv, each with its reason).
# Same as the 12-16 step: marks them not_relevant (export, MAP_FAIRE and
# remap_all skip them), cancels their waiting tasks, and moves any sample
# also linked to a kept study off them (re-homed + unlinked, with exclusion
# records), so no kept study loses a sample. Runs at the start of the next
# discovery chain job (name order).
#   git pull
#   cp cluster/db_steps/drop_nonmarine_studies_2026-12-19.sh data/db_steps/pending/
set -euo pipefail
OUT=data/audits/drop_studies_2026-12-19
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
python scripts/drop_studies.py --db "${DB_FILE}" --studies curation/drop_studies_2026-12-19.csv --out "${OUT}" --apply --run-label drop-studies-2026-12-19
echo "drop studies done: $(date)"
