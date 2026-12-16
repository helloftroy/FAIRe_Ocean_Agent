#!/bin/bash
# Raw fact inventory (explore.md A2c, 2026-11-30): every source type x fact
# type x raw field with counts, to find repository fields never mapped
# (target_gene, primers). Read-only (immutable), so it
# refuses to start while a job that writes the database is running.
#   sbatch --account=191001-364393 cluster/run_repo_fact_types.sbatch
# Output: data/audits/repo_fact_types/fact_types.csv
#SBATCH --job-name=faire_repo_fact_types
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=32G
#SBATCH --time=48:00:00
#SBATCH --output=logs/repo_fact_types_%j.out
#SBATCH --error=logs/repo_fact_types_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
export PYTHONUNBUFFERED=1
# the GROUP BY sorts every raw fact: keep SQLite temp files on scratch, not /tmp
export SQLITE_TMPDIR="$(pwd)/data/tmp_sqlite"
mkdir -p "${SQLITE_TMPDIR}"
# shellcheck source=/dev/null
source cluster/env_activate.sh
if squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qE "^faire_(remap|extraction|curation|fill_capped|discovery|discovery_parallel)$"; then
  echo "A job that writes the database is running: run this after it finishes." >&2
  exit 3
fi
echo "Job started: $(date)"
python scripts/explore/repo_fact_types.py "${DB_FILE:-$(pwd)/data/fair_ocean.db}" data/audits/repo_fact_types
echo "Job finished: $(date)"
