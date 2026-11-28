#!/bin/bash
# Parallel FAIRe export (2026-11-28): the single-job export ran past 48 h.
# Submits SHARDS array jobs (cluster/run_export_shard.sbatch) and, after all
# of them succeed, cluster/run_export.sbatch in merge mode (joins the shards,
# writes field_reference + api_paper_corrections, then the strict copy and
# fill summary as before).
#
#   bash cluster/run_export_sharded.sh faire_2026-11-28 [SHARDS]
#
# Re-running the same command after a time limit or failure redoes only the
# shards that did not finish.
set -euo pipefail
EXPORT_NAME="${1:?usage: bash cluster/run_export_sharded.sh EXPORT_NAME [SHARDS]}"
SHARDS="${2:-24}"
ACCOUNT="${ACCOUNT:-191001-364393}"
mkdir -p logs
ARRAY=$(sbatch --parsable --account="${ACCOUNT}" --array=0-$((SHARDS - 1)) \
  --export=ALL,EXPORT_NAME="${EXPORT_NAME}",SHARDS="${SHARDS}" cluster/run_export_shard.sbatch)
MERGE=$(sbatch --parsable --account="${ACCOUNT}" --dependency=afterok:"${ARRAY}" \
  --export=ALL,EXPORT_NAME="${EXPORT_NAME}",MERGE_SHARDS="${SHARDS}" cluster/run_export.sbatch)
echo "shards: job ${ARRAY} (${SHARDS} array tasks); merge + strict + fill summary: job ${MERGE} (waits for all shards)"
echo "progress: ls -d data/exports/${EXPORT_NAME}_shards/shard_[0-9]* 2>/dev/null | grep -vc tmp"
