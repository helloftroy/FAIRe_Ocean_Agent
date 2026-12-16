#!/bin/bash
# LLM + regex rerun, step 1 (explore.md A2e, 2026-11-30): build the paper
# bundle (text the fixed extractors select, regex hints, new regex facts)
# for the 3,625 full-text studies in reference/llm_rerun/studies_2026-11-30.csv.
# Read-only on the database (immutable open), no network (Europe PMC full
# text from the HTTP cache only), so it refuses to start while a job that
# writes the database is running.
#   sbatch --account=191001-364393 cluster/run_llm_rerun_bundle.sbatch
# Output: data/llm_rerun_2026-11-30/ and data/llm_rerun_2026-11-30.tar.gz
#SBATCH --job-name=faire_llm_rerun_bundle
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=16G
#SBATCH --time=48:00:00
#SBATCH --output=logs/llm_rerun_bundle_%j.out
#SBATCH --error=logs/llm_rerun_bundle_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
export PYTHONUNBUFFERED=1
export FAIR_OCEAN_SQLITE_IMMUTABLE=1
export FAIR_OCEAN_EXTRACTION_CACHE_ONLY=1
# shellcheck source=/dev/null
source cluster/env_activate.sh
if squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qE "^faire_(remap|extraction|curation|fill_capped|discovery|discovery_parallel)$"; then
  echo "A job that writes the database is running: run this after it finishes." >&2
  exit 3
fi
echo "Job started: $(date)"
OUT=data/llm_rerun_2026-11-30
python scripts/llm_rerun/build_bundle.py reference/llm_rerun/studies_2026-11-30.csv "${OUT}"
tar -czf "${OUT}.tar.gz" -C data llm_rerun_2026-11-30
ls -la "${OUT}.tar.gz"
echo "Job finished: $(date)"
