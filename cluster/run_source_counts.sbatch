#!/bin/bash
# Study counts per discovery source and the seed-discovery funnel per
# repository (docs/pipeline_overview.md, 2026-12-01). Read-only
# (immutable), so it refuses to start while a job that writes the
# database is running.
#   sbatch --account=191001-364393 cluster/run_source_counts.sbatch
# Output: data/audits/source_counts/ (rsync back to the laptop)
#SBATCH --job-name=faire_source_counts
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=32G
#SBATCH --time=48:00:00
#SBATCH --output=logs/source_counts_%j.out
#SBATCH --error=logs/source_counts_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
export PYTHONUNBUFFERED=1
export SQLITE_TMPDIR="$(pwd)/data/tmp_sqlite"
mkdir -p "${SQLITE_TMPDIR}"
# shellcheck source=/dev/null
source cluster/env_activate.sh
if squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qE "^faire_(remap|extraction|curation|fill_capped|discovery|discovery_parallel)$"; then
  echo "A job that writes the database is running: run this after it finishes." >&2
  exit 3
fi
echo "Job started: $(date)"
python scripts/explore/source_counts.py "${DB_FILE:-$(pwd)/data/fair_ocean.db}" data/audits/source_counts \
  data/seed_discovery/*.sqlite data/jgi_gold/gold_sharded.sqlite
echo "Job finished: $(date)"
