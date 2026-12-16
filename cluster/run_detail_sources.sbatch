#!/bin/bash
# Where each detail comes from (explore.md A2, 2026-11-30): repository
# record vs paper vs both, per study and FAIRe field, plus ENA library
# strategy per study. Read-only on the database (immutable open), so it
# refuses to start while a job that writes the database is running.
#   sbatch --account=191001-364393 cluster/run_detail_sources.sbatch
# Output: data/audits/detail_sources/{value_sources,library_strategy}.csv
#SBATCH --job-name=faire_detail_sources
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=32G
#SBATCH --time=48:00:00
#SBATCH --output=logs/detail_sources_%j.out
#SBATCH --error=logs/detail_sources_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
export PYTHONUNBUFFERED=1
# shellcheck source=/dev/null
source cluster/env_activate.sh
if squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qE "^faire_(remap|extraction|curation|fill_capped|discovery|discovery_parallel)$"; then
  echo "A job that writes the database is running: run this after it finishes." >&2
  exit 3
fi
echo "Job started: $(date)"
python scripts/explore/detail_sources.py "${DB_FILE:-$(pwd)/data/fair_ocean.db}" data/audits/detail_sources
echo "Job finished: $(date)"
