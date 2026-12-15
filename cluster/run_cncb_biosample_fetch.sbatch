#!/bin/bash
# CNCB BioSample attributes, step 1 of 2 (2026-12-15, explore.md A2m): fetch
# the English BioSample page of every SAMC sample in the relink snapshot.
# Internet only, no database writes (the snapshot is opened immutable), so
# it runs beside discovery. About 1 page per second: ~7 h for ~23,000
# samples. Resumable: re-submit and it skips pages already in the file.
#   sbatch --account=191001-364393 cluster/run_cncb_biosample_fetch.sbatch
# Step 2 (load into the database + re-map) is the db step
# cluster/db_steps/cncb_biosample_load_2026-12-15.sh.
#SBATCH --job-name=faire_cncb_fetch
#SBATCH --partition=service
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
#SBATCH --time=48:00:00
#SBATCH --output=logs/cncb_fetch_%j.out
#SBATCH --error=logs/cncb_fetch_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs data/cncb_biosample
export PYTHONUNBUFFERED=1
# shellcheck source=/dev/null
source cluster/env_activate.sh
SNAP="${SNAP:-data/snapshots/fair_ocean_relink-2026-12-14.db}"
echo "Job started: $(date); snapshot ${SNAP}"
python scripts/cncb_biosample_attributes.py fetch --db "${SNAP}" --out data/cncb_biosample/pages.jsonl
python - <<'EOF'
import json, collections
c = collections.Counter()
for line in open("data/cncb_biosample/pages.jsonl"):
    p = json.loads(line)
    c["status " + str(p.get("status"))] += 1
    c["with attributes"] += bool(p.get("attributes"))
    c["sample type: " + (p.get("sample_type") or "-")[:40]] += 1
for k, v in sorted(c.items(), key=lambda kv: -kv[1])[:25]:
    print(f"  {v:>7,}  {k}")
EOF
echo "Job finished: $(date)"
