#!/bin/bash
# Mapping-gap check (explore.md A2b, 2026-11-30): raw facts, sources and
# FAIRe values of the 20 studies whose papers were read by hand
# (reference/gap_check/studies_2026-11-30.csv). Read-only (immutable), so it
# refuses to start while a job that writes the database is running.
#   sbatch --account=191001-364393 cluster/run_gap_raw_facts.sbatch
# Output: data/audits/gap_check/{sources,raw_facts,standardized}.csv
#SBATCH --job-name=faire_gap_raw_facts
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=48:00:00
#SBATCH --output=logs/gap_raw_facts_%j.out
#SBATCH --error=logs/gap_raw_facts_%j.err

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
python scripts/explore/gap_raw_facts.py reference/gap_check/studies_2026-11-30.csv "${DB_FILE:-$(pwd)/data/fair_ocean.db}" data/audits/gap_check
echo "Job finished: $(date)"
