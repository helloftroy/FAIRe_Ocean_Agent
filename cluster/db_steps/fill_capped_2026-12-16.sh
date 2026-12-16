#!/bin/bash
# Fill BioSamples past the 300-per-BioProject cap and ENA runs past the
# 500-per-study cap, for kept studies only (2026-12-16, explore.md A2r):
# about 10% of never-mapped samples had no BioSample facts at all.
# scripts/fill_capped_projects.py skips not_relevant and merged studies,
# projects curation dropped, deleted samples and non-marine samples. No dry
# run (user decision: backups + the snapshot audit are the check). Needs
# the internet: runs as a db step inside a discovery job (service).
# Name order puts it after the drop steps and before the snapshot step.
#   git pull
#   cp cluster/db_steps/fill_capped_2026-12-16.sh data/db_steps/pending/
set -euo pipefail
OUT=data/audits/fill_capped_2026-12-16
mkdir -p "${OUT}"
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
START=$(date -u +"%Y-%m-%d %H:%M:%S")
echo "=== fill ($(date)) ==="
python scripts/fill_capped_projects.py
echo "=== studies that got new samples or runs ($(date)) ==="
python - "${DB_FILE}" "${START}" "${OUT}/studies.txt" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
s = sorted({sid for (sid,) in c.execute("select distinct study_id from sources where created_at >= ? "
                                         "and source_name in ('ncbi_biosample', 'ena')", (sys.argv[2],)) if sid})
open(sys.argv[3], "w").write("".join(f"{x}\n" for x in s))
print(f"{len(s):,} studies -> {sys.argv[3]}")
PY
if [ -s "${OUT}/studies.txt" ]; then
  python scripts/remap_all.py --label fill-capped-2026-12-16 --studies "${OUT}/studies.txt"
  python - "${DB_FILE}" "${START}" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 6000 where task_type = 'MAP_FAIRE' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} MAP_FAIRE tasks moved to the front")
PY
fi
echo "fill capped done: $(date)"
