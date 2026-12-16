#!/bin/bash
# One shard of a parallel FAIRe export (2026-11-28): export-faire --shard
# I/N for the per-study tables. Read-only on the database, so all shards
# run at once. Submit through cluster/run_export_sharded.sh, which also
# queues the merge. A finished shard is skipped on re-submit (it is written
# to shard_I.tmp and renamed only when complete), so after a time limit or
# a failure, re-running the same command redoes only the missing shards.
#SBATCH --job-name=faire_export_shard
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=32G
#SBATCH --time=48:00:00
#SBATCH --output=logs/export_shard_%A_%a.out
#SBATCH --error=logs/export_shard_%A_%a.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
: "${EXPORT_NAME:?set EXPORT_NAME}"
: "${SHARDS:?set SHARDS}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
export PYTHONUNBUFFERED=1
export FAIR_OCEAN_SKIP_SQLITE_WAL=1
export FAIR_OCEAN_PRIMER_CORPUS_CACHE=1  # 2026-12-02: primer library built once per job
# shellcheck source=/dev/null
source cluster/env_activate.sh
DB_FILE="${DB_FILE:-$(pwd)/data/fair_ocean.db}"
export FAIR_OCEAN_DATABASE_URL="sqlite:///${DB_FILE}"
# Read-only, no SQLite locking (2026-11-30: with locking, parallel shards on
# Lustre failed with "locking protocol" or ran past 48 h). Safe only while
# nothing writes the database, so refuse to start if a writer job runs.
export FAIR_OCEAN_SQLITE_IMMUTABLE=1
export FAIR_OCEAN_SQLITE_CACHE_MB="${FAIR_OCEAN_SQLITE_CACHE_MB:-8192}"
# A copy (DB_FILE under data/snapshots/, 2026-12-12) can be exported while
# discovery writes the live database.
if [ "${DB_FILE}" = "$(pwd)/data/fair_ocean.db" ] && \
   squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qE "^faire_(remap|extraction|curation|fill_capped|discovery|discovery_parallel)$"; then
  echo "A job that writes the database is running: export after it finishes." >&2
  exit 3
fi
I="${SLURM_ARRAY_TASK_ID:?submit as an array job}"
ROOT="data/exports/${EXPORT_NAME}_shards"
DONE="${ROOT}/shard_${I}"
if [ -d "${DONE}" ]; then
  echo "shard ${I} already done: ${DONE}"
  exit 0
fi
TMP="${DONE}.tmp"
rm -rf "${TMP}"
echo "Job started: $(date)  shard ${I}/${SHARDS}"
python -m fair_ocean_agent.cli export-faire --output "${TMP}" --shard "${I}/${SHARDS}" \
  --table projectMetadata --table sampleMetadata --table experimentRunMetadata
mv "${TMP}" "${DONE}"
echo "Job finished: $(date)"
