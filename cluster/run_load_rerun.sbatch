#!/bin/bash
# Load the LLM + regex rerun results and re-map the affected studies
# (explore.md A2e, 2026-12-01; user approved overwriting the old paper
# values on 2026-12-01). WRITES THE DATABASE when LOAD_APPLY=1.
#
# Before submitting: unpack the results next to the cluster's own bundle
#   tar xzf data/llm_rerun_results_2026-12-01.tar.gz -C data/
# (adds data/llm_rerun_2026-11-30/results/*.json and claude_ledger.json).
#
#   dry run only (counts, nothing written):
#     sbatch --account=191001-364393 cluster/run_load_rerun.sbatch
#   load + backup + remap of the loaded studies:
#     sbatch --account=191001-364393 --export=ALL,LOAD_APPLY=1 cluster/run_load_rerun.sbatch
#   restart after a cancel (only maps what is still queued, no load/backup):
#     sbatch --account=191001-364393 --export=ALL,RESUME=1 cluster/run_load_rerun.sbatch
#   (add UNPARK=1 to put parked studies back in the queue first)
# Output: data/audits/llm_rerun_load/ (load_summary.csv, studies.txt)
#SBATCH --job-name=faire_remap
# (named faire_remap so the other read-only jobs' writer guards see it)
# Partition: morrill (CPU, no internet).
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=1
#SBATCH --mem=64G
#SBATCH --time=48:00:00
#SBATCH --output=logs/load_rerun_%j.out
#SBATCH --error=logs/load_rerun_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs
export PYTHONUNBUFFERED=1
export FAIR_OCEAN_SKIP_SQLITE_WAL=1
# Speed fix 2026-12-02: a 16 GB SQLite page cache (default is 2 MB) and
# the primer library built once per job (mapping/primer_library.py).
export FAIR_OCEAN_SQLITE_CACHE_MB="${FAIR_OCEAN_SQLITE_CACHE_MB:-16384}"
export FAIR_OCEAN_PRIMER_CORPUS_CACHE=1
# shellcheck source=/dev/null
source cluster/env_activate.sh
DB_FILE="${DB_FILE:-$(pwd)/data/fair_ocean.db}"
export FAIR_OCEAN_DATABASE_URL="sqlite:///${DB_FILE}"
BUNDLE="${BUNDLE:-data/llm_rerun_2026-11-30}"
OUT="${OUT:-data/audits/llm_rerun_load}"
echo "Job started: $(date)  db: ${DB_FILE}"

if squeue -u "$USER" -h -o "%j %i" | grep -E "^faire_(discovery|discovery_parallel|extraction|curation|fill_capped|biosample_fill) " ; then
  echo "A job that writes the database is running: stop it first." >&2
  exit 3
fi
n_results=$(ls "${BUNDLE}"/results/*.json 2>/dev/null | wc -l)
echo "results in bundle: ${n_results}"
if [ "${n_results}" -lt 3000 ]; then
  echo "Expected ~3,573 results in ${BUNDLE}/results: unpack data/llm_rerun_results_2026-12-01.tar.gz first." >&2
  exit 4
fi
python -m alembic -c alembic.ini upgrade head

# RESUME=1 (2026-12-02): the load and the queueing are done, so skip the
# dry run, backup, load and re-queueing (about 2 h together) and go
# straight to mapping the studies still in the queue.
if [ "${RESUME:-0}" = "1" ]; then
  echo "== resume: map the queued studies, smallest first"
  # Smallest study first; a study still 'running' from a stopped worker is
  # parked (manual review), not retried (with UNPARK=1 it goes back in the
  # queue instead). TASK_LIMIT (seconds, default 0 = no limit since
  # 2026-12-02: a parked study loses all its work) parks a longer study.
  # If a study is stuck inside SQLite, the worker prints its stack to the
  # .err log and exits; the loop parks it and starts the worker again.
  for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if [ "${attempt}" = 1 ] && [ "${UNPARK:-0}" = "1" ]; then
      python scripts/order_map_queue.py "${DB_FILE}" --unpark
    fi
    python scripts/order_map_queue.py "${DB_FILE}" --park-running
    if python -m fair_ocean_agent.cli worker --task-type MAP_FAIRE --until-empty \
        --task-time-limit-seconds "${TASK_LIMIT:-0}" --worker-id "remap-rerun-${SLURM_JOB_ID}-${attempt}"; then
      break
    fi
    echo "worker exited (attempt ${attempt}): parking the stuck study and starting again"
  done
  echo "== parked studies (map separately):"
  python scripts/order_map_queue.py "${DB_FILE}" --report
  python -m fair_ocean_agent.cli status
  echo "Job finished: $(date)"
  exit 0
fi

echo "== dry run"
python scripts/llm_rerun/load_results.py "${BUNDLE}" "${OUT}/dry_run" --dry-run --commit-every 500

if [ "${LOAD_APPLY:-0}" != "1" ]; then
  echo "Dry run only (set LOAD_APPLY=1 to load). Summary: ${OUT}/dry_run/load_summary.csv"
  exit 0
fi

BAK="${DB_FILE}.bak-pre-llm-rerun-$(date +%Y%m%d)"
# One backup per load: a restart on a later day must not copy the database
# again (2026-12-02: the restart made a second, post-load copy).
if [ "${SKIP_BACKUP:-0}" != "1" ] && ! ls "${DB_FILE}".bak-pre-llm-rerun-* >/dev/null 2>&1; then
  need=$(stat -c %s "${DB_FILE}")
  free=$(df --output=avail -B1 "$(dirname "${DB_FILE}")" | tail -1)
  if [ "${free}" -lt "$((need + need / 10))" ]; then
    echo "Not enough space for a backup copy (${need} bytes needed, ${free} free)." >&2
    exit 5
  fi
  echo "== backup to ${BAK}"
  cp "${DB_FILE}" "${BAK}"
fi

echo "== load"
python scripts/llm_rerun/load_results.py "${BUNDLE}" "${OUT}" --commit-every 100
awk -F, 'NR > 1 && ($4 == "loaded" || $4 == "already loaded") {print $1}' "${OUT}/load_summary.csv" | sort -u > "${OUT}/studies.txt"
echo "studies to re-map: $(wc -l < "${OUT}/studies.txt")"

echo "== re-map the loaded studies (and studies sharing samples with them)"
python scripts/remap_all.py --label llm-rerun-2026-12 --studies "${OUT}/studies.txt"
# A cancelled earlier run leaves its in-flight study 'running': put it back
# in the queue (no other writer can be running, checked above).
python -m fair_ocean_agent.cli release-stale-claims --stale-after-minutes 0
python -m fair_ocean_agent.cli worker --task-type MAP_FAIRE --until-empty --worker-id "remap-rerun-${SLURM_JOB_ID}"
python -m fair_ocean_agent.cli status
echo "Job finished: $(date)"
echo "Next: export (cluster/run_export_sharded.sh), then scripts/faire_strict/correct_to_faire.py."
