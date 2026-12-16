#!/bin/bash
# Stage 1: discovery + retrieval. No LLM calls at all -- this is the
# HTTPS-capable, CPU-only half of the pipeline (Crossref/Europe PMC/NCBI/
# ENA/OBIS/GBIF/DataCite/BCO-DMO/PANGAEA API calls). Also warms the
# on-disk response cache (data/cache/<source>/*, keyed by request URL) for
# every paper's full text and supplement files -- run_extraction.sbatch
# reads that same cache on the GPU node and never needs its own network
# access as a result. Run this BEFORE run_extraction.sbatch.
#
# Partition name below is copied from multimodal_granite's own
# run_crcp_tile_download.sbatch (its HTTPS-capable job) -- double check
# this is the right partition name for your account before submitting.
#SBATCH --job-name=faire_discovery
#SBATCH --partition=service
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=48:00:00
#SBATCH --output=logs/discovery_%j.out
#SBATCH --error=logs/discovery_%j.err

set -euo pipefail
# $(dirname "$0") is NOT reliable here -- sbatch commonly stages/copies the
# submitted script before running it, so $0 can point at a spool directory
# you don't have write access to, not this repo. SLURM_SUBMIT_DIR is the
# standard, reliable way to get back to wherever `sbatch` was actually run
# from (confirmed live: this exact mkdir failed with "Permission denied"
# using the dirname approach).
: "${SLURM_SUBMIT_DIR:?SLURM_SUBMIT_DIR is unset -- this script must be run via sbatch, not directly.}"
cd "${SLURM_SUBMIT_DIR}"   # repo root (fair_ocean_agent/), i.e. wherever you ran `sbatch cluster/run_discovery.sbatch` from
mkdir -p logs
# Python defaults to fully-buffered stdout when it isn't a TTY (always
# true under sbatch, since output goes to a log file) -- a long-running
# job's own periodic progress logging can sit in that buffer for its
# entire runtime with nothing ever reaching the .out file, looking
# exactly like a silently-stuck job even though it's working fine.
export PYTHONUNBUFFERED=1
export FAIR_OCEAN_SKIP_SQLITE_WAL=1  # this cluster's Lustre mount cannot do WAL locking -- skip the attempt outright, see database/session.py

if [ ! -f cluster/env_activate.sh ]; then
  echo "cluster/env_activate.sh is missing -- run ./cluster/setup_env.sh first." >&2
  exit 2
fi
# shellcheck source=/dev/null
source cluster/env_activate.sh

echo "Job started: $(date)"
echo "Host: $(hostname)"
echo "Working directory: $(pwd)"
python --version

export FAIR_OCEAN_DATABASE_URL="${FAIR_OCEAN_DATABASE_URL:-sqlite:///$(pwd)/data/fair_ocean.db}"
SEED_FILE="${SEED_FILE:-cluster/seeds_five_papers.csv}"
echo "Database: ${FAIR_OCEAN_DATABASE_URL}"
echo "Seed file: ${SEED_FILE}"
# Citation expansion stays paused (2026-10-13, see cluster/README.md):
# without this, --until-empty would also work through the ~679k pending
# citation lookups. Pass FAIR_OCEAN_CITATION_EXPANSION_ENABLED=1 to resume.
export FAIR_OCEAN_CITATION_EXPANSION_ENABLED="${FAIR_OCEAN_CITATION_EXPANSION_ENABLED:-0}"
echo "Citation expansion enabled: ${FAIR_OCEAN_CITATION_EXPANSION_ENABLED}"
# NCBI key check (2026-12-09): a rejected key would make every NCBI call
# fail, so test it once; on a rejection, warn and run without it (3/s).
if [ -n "${NCBI_API_KEY:-}" ]; then
  ncbi_reply=$(curl -s -m 30 "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/einfo.fcgi?db=bioproject&retmode=json&api_key=${NCBI_API_KEY}" || true)
  if echo "${ncbi_reply}" | grep -q '"einforesult"'; then
    echo "NCBI_API_KEY: accepted by NCBI (10 requests/s)"
  elif echo "${ncbi_reply}" | grep -qi 'api.key'; then
    echo "WARNING: NCBI rejected NCBI_API_KEY (${ncbi_reply:0:120}); continuing without it (3 requests/s)" >&2
    echo "WARNING: NCBI rejected NCBI_API_KEY; continuing without it (3 requests/s)"
    unset NCBI_API_KEY
  else
    echo "NCBI_API_KEY: could not check (no reply from NCBI); using it as given"
  fi
else
  echo "NCBI_API_KEY: not set (3 requests/s)"
fi
if squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qE "^faire_(remap|extraction|curation|fill_capped|export|load_rerun)$"; then
  echo "Another job that writes the database is running: start discovery after it finishes." >&2
  exit 3
fi
if squeue -u "$USER" -h -t RUNNING -o "%i %j" | awk -v me="${SLURM_JOB_ID}" '$2=="faire_discovery" && $1!=me' | grep -q .; then
  echo "Another faire_discovery job is already running: not starting a second worker on the same database." >&2
  exit 3
fi

# --- Self-chaining (2026-12-09) ---------------------------------------
# Each job queues its own successor at start (afterany: it starts when
# this one ends, however it ends), so a queue bigger than 48 hours keeps
# going without resubmitting by hand. The successor is cancelled again
# when this job finishes the whole script (queue done), or when it fails
# within its first 30 minutes (a real error, not a time limit: stops a
# loop of failing jobs). CHAIN_MAX caps the chain (default 6 jobs, about
# 12 days); CHAIN_INDEX counts it. Continuation jobs skip ingest-seeds,
# since the seeds and their tasks are already in the database.
# Set CHAIN_MAX=1 for a single job with no successor.
CHAIN_INDEX="${CHAIN_INDEX:-1}"
CHAIN_MAX="${CHAIN_MAX:-6}"
JOB_START=$(date +%s)
NEXT_JOB=""
TIMED_OUT=0
echo "Chain: job ${CHAIN_INDEX} of at most ${CHAIN_MAX}"
if [ "${CHAIN_INDEX}" -lt "${CHAIN_MAX}" ]; then
  THIS_JOB="${SLURM_JOB_ID}"
  THIS_ACCOUNT="${SLURM_JOB_ACCOUNT:-191001-364393}"
  # The successor must not inherit this job's own SLURM_* settings.
  NEXT_JOB=$(env $(compgen -e | grep '^SLURM_' | sed 's/^/-u /') \
    sbatch --parsable --account="${THIS_ACCOUNT}" --dependency="afterany:${THIS_JOB}" \
    --export=ALL,CHAIN_INDEX=$((CHAIN_INDEX + 1)),CHAIN_MAX="${CHAIN_MAX}" \
    cluster/run_discovery.sbatch)
  echo "Chain: queued job ${NEXT_JOB} to continue after this one"
else
  echo "Chain: last job allowed by CHAIN_MAX, nothing queued after it"
fi
on_term() { TIMED_OUT=1; echo "Chain: received SIGTERM (time limit or scancel) at $(date)"; exit 143; }
on_exit() {
  rc=$?
  elapsed=$(( $(date +%s) - JOB_START ))
  if [ -n "${NEXT_JOB}" ]; then
    if [ "${rc}" -eq 0 ]; then
      scancel "${NEXT_JOB}" && echo "Chain: discovery finished, cancelled queued job ${NEXT_JOB}"
    elif [ "${TIMED_OUT}" -eq 0 ] && [ "${elapsed}" -lt 1800 ]; then
      scancel "${NEXT_JOB}" && echo "Chain: failed after ${elapsed}s (exit ${rc}), cancelled queued job ${NEXT_JOB} -- check this log"
    else
      echo "Chain: stopped after ${elapsed}s (exit ${rc}); job ${NEXT_JOB} continues the work"
    fi
  fi
}
trap on_term TERM
trap on_exit EXIT

# init-db (Base.metadata.create_all) only creates tables that don't exist
# yet -- it never adds a new column to an already-existing table, so an
# already-populated database silently stays on its old schema forever
# after a code update that adds a migration, until something actually
# breaks on the missing column. alembic upgrade head replaces it here:
# confirmed live it builds the exact same full schema from nothing on a
# brand-new database too, so this is safe unconditionally, fresh or not.
python -m alembic -c alembic.ini upgrade head
# SEED_FILE may list several files, space-separated (2026-12-04: ENA
# community seeds + new-PDF seeds in one run).
if [ "${CHAIN_INDEX}" -eq 1 ]; then
  for f in ${SEED_FILE}; do
    echo "=== ingest-seeds ${f} ==="
    python -m fair_ocean_agent.cli ingest-seeds "${f}"
  done
  python -m fair_ocean_agent.cli enqueue-seed-backfill
else
  echo "=== continuation job: seeds already ingested, skipping ingest-seeds ==="
fi
# A job that ended at its time limit leaves its in-flight task "claimed";
# put it back in the queue. Safe: no other discovery worker is running
# (checked above), so every claim left is stale.
python -m fair_ocean_agent.cli release-stale-claims --stale-after-minutes 0 --hung-after-seconds "${TASK_TIME_LIMIT:-0}"

# --- Queued database steps (2026-12-09) ---------------------------------
# On this Lustre mount a lock only works on the node that took it, so
# nothing outside this job can write (or even plainly read) the database
# while discovery runs: "locking protocol". Put a bash script in
# data/db_steps/pending/ and the next discovery job runs it here, before
# the worker, on the job's own node. Scripts run in name order; each one's
# output goes to logs/db_step_<name>_<jobid>.log and the script moves to
# data/db_steps/done/ (exit 0) or data/db_steps/failed/. A failed step
# does not stop discovery.
mkdir -p data/db_steps/pending data/db_steps/done data/db_steps/failed
for step in data/db_steps/pending/*.sh; do
  [ -e "${step}" ] || continue
  name="$(basename "${step}" .sh)"
  echo "=== db step ${name} (log: logs/db_step_${name}_${SLURM_JOB_ID}.log) ==="
  if bash "${step}" > "logs/db_step_${name}_${SLURM_JOB_ID}.log" 2>&1; then
    mv "${step}" data/db_steps/done/ && echo "db step ${name}: done"
  else
    mv "${step}" data/db_steps/failed/ && echo "db step ${name}: FAILED -- see its log"
  fi
done
# STEPS_ONLY=1 (2026-12-16): run the queued internet steps (cap fill, CNCB
# load ...) and stop, with no discovery worker and no successor; chain the
# CPU job after it: sbatch --dependency=afterok:<this job> run_offline_steps.sbatch
if [ "${STEPS_ONLY:-0}" = "1" ]; then
  echo "STEPS_ONLY=1: db steps done, not starting the worker ($(date))"
  exit 0
fi
# MAP_FAIRE is CPU work: it waits for cluster/run_offline_steps.sbatch on a
# morrill node (64 GB, large SQLite cache), not this service (DTN) node.
# DISCOVERY_SKIP_TYPES="" claims everything again.
SKIP_ARGS=()
for t in ${DISCOVERY_SKIP_TYPES-MAP_FAIRE}; do SKIP_ARGS+=(--skip-task-type "$t"); done
# Worker with restart (2026-12-10). Found live: job 96526 ended after
# 8.8 h with exit 1 -- one task hung past TASK_TIME_LIMIT and the worker's
# hard backstop (faulthandler) dumped the stack to the .err log and ended
# the process. Now the hung task goes to manual review and the worker
# starts again in this same job. Gives up (exit 1) after
# MAX_WORKER_RESTARTS restarts, or when the worker fails twice in a row
# within 2 minutes of starting (a real bug, not one bad study).
run_worker() {
  local restarts=0 quick_fails=0 started rc
  while true; do
    started=$(date +%s)
    rc=0
    python -m fair_ocean_agent.cli worker --until-empty --no-llm ${SKIP_ARGS[@]+"${SKIP_ARGS[@]}"} \
      ${TASK_TIME_LIMIT:+--task-time-limit-seconds ${TASK_TIME_LIMIT}} \
      --progress-every "${PROGRESS_EVERY:-5}" || rc=$?
    [ "${rc}" -eq 0 ] && return 0
    restarts=$((restarts + 1))
    if [ $(( $(date +%s) - started )) -lt 120 ]; then quick_fails=$((quick_fails + 1)); else quick_fails=0; fi
    echo "Worker stopped with exit ${rc} at $(date) (restart ${restarts}); stack in the .err log"
    if [ "${quick_fails}" -ge 2 ] || [ "${restarts}" -gt "${MAX_WORKER_RESTARTS:-20}" ]; then
      echo "Worker keeps failing -- not restarting again" >&2
      return 1
    fi
    python -m fair_ocean_agent.cli release-stale-claims --stale-after-minutes 0 --hung-after-seconds "${TASK_TIME_LIMIT:-0}"
  done
}

# --no-llm is belt-and-suspenders here: none of the three LLM task types
# (EXTRACT_TEXT_FACTS/EXTRACT_SUPPLEMENT_TEXT_FACTS/VALIDATE_EVIDENCE)
# ever get enqueued by anything this script calls -- each is strictly
# behind its own explicit enqueue-*-backfill command, none of which are
# run here -- but the flag costs nothing and guarantees it even if that
# ever changes.
run_worker

echo "=== identifiers/full-text discovery done -- warming supplement cache ==="
python -m fair_ocean_agent.cli enqueue-supplement-discovery-backfill
run_worker
python -m fair_ocean_agent.cli enqueue-supplement-retrieval-backfill
run_worker

# Auto-fetch is a no-op (skips before any network call) for anything that
# already has a PMCID or PDF, so it's safe and cheap to always run here --
# it only ever fills in the gap for a study whose only route to a real
# open-access PDF is this OpenAlex-driven lookup, not the PMCID path
# already tried during discovery above.
echo "=== auto-fetching open-access PDFs for anything discovery didn't already grab ==="
python scripts/auto_fetch_missing_pdfs.py

# The actual answer to "which papers have confirmed samples vs. still
# need a manually-supplied PDF vs. have no sample data at all" -- this is
# the file worth checking after a run, not just the task-queue counts
# below. Lands in data/paper_classification/*.csv on the cluster.
echo "=== classifying: confirmed samples / needs a manual PDF / no sample data ==="
python scripts/classify_papers.py

echo "=== discovery stage complete ==="
python -m fair_ocean_agent.cli status

echo "Job finished: $(date)"
echo "Next: submit run_extraction.sbatch (same FAIR_OCEAN_DATABASE_URL, same repo checkout)."
