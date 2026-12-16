#!/bin/bash
# CPU work that needs no internet, on a morrill node instead of the service
# (DTN) node (2026-12-16, explore.md A2r): queued offline db steps, then every
# waiting MAP_FAIRE, optionally a snapshot copy, optionally discovery again.
# The discovery job skips MAP_FAIRE (run_discovery.sbatch), so mapping
# happens here, with 64 GB, a 16 GB SQLite cache and the primer library
# built once (the 2026-12-02 speed fixes the discovery job never had).
#
# The database must not be used by two nodes at once (Lustre locks are per
# node), so this refuses to start while a faire_discovery job runs, and its
# job name (faire_remap) makes discovery refuse to start while it runs.
#
# Offline steps: bash scripts in data/db_steps/offline_pending/, run in name
# order, moved to offline_done/ or offline_failed/, logs in
# logs/offline_step_<name>_<jobid>.log. Internet steps (cap fill, fetches)
# stay in data/db_steps/pending/ for the discovery job.
#
#   sbatch --account=191001-364393 [--dependency=afterok:<discovery job>] \
#     --export=ALL,SNAPSHOT_LABEL=mapped-2026-12-16,RESTART_DISCOVERY=1 cluster/run_offline_steps.sbatch
# SNAPSHOT_LABEL: copy to data/snapshots/fair_ocean_<label>.db after the drain.
# RESTART_DISCOVERY=1: submit run_discovery.sbatch (continuation, CHAIN_MAX
# default 8, TASK_TIME_LIMIT default 600) when this job ends successfully;
# NCBI_API_KEY must be set in the shell that submits this job.
#SBATCH --job-name=faire_remap
#SBATCH --partition=morrill
#SBATCH --cpus-per-task=4
#SBATCH --mem=64G
#SBATCH --time=48:00:00
#SBATCH --output=logs/offline_steps_%j.out
#SBATCH --error=logs/offline_steps_%j.err

set -euo pipefail
: "${SLURM_SUBMIT_DIR:?run via sbatch}"
cd "${SLURM_SUBMIT_DIR}"
mkdir -p logs data/db_steps/offline_pending data/db_steps/offline_done data/db_steps/offline_failed
export PYTHONUNBUFFERED=1
export FAIR_OCEAN_SKIP_SQLITE_WAL=1
export FAIR_OCEAN_SQLITE_CACHE_MB="${FAIR_OCEAN_SQLITE_CACHE_MB:-16384}"
export FAIR_OCEAN_PRIMER_CORPUS_CACHE=1
# shellcheck source=/dev/null
source cluster/env_activate.sh
export FAIR_OCEAN_DATABASE_URL="${FAIR_OCEAN_DATABASE_URL:-sqlite:///$(pwd)/data/fair_ocean.db}"
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
echo "Job started: $(date)  host: $(hostname)  db: ${DB_FILE}"

if squeue -u "$USER" -h -t RUNNING -o "%j" | grep -qx "faire_discovery"; then
  echo "A faire_discovery job is running: this needs the database alone. Stop it, or submit with --dependency=afterok:<its id>." >&2
  exit 3
fi
python -m alembic -c alembic.ini upgrade head
python -m fair_ocean_agent.cli release-stale-claims --stale-after-minutes 0

for step in data/db_steps/offline_pending/*.sh; do
  [ -e "${step}" ] || continue
  name="$(basename "${step}" .sh)"
  echo "=== offline step ${name} (log: logs/offline_step_${name}_${SLURM_JOB_ID}.log) ==="
  if bash "${step}" > "logs/offline_step_${name}_${SLURM_JOB_ID}.log" 2>&1; then
    mv "${step}" data/db_steps/offline_done/ && echo "offline step ${name}: done"
  else
    mv "${step}" data/db_steps/offline_failed/ && echo "offline step ${name}: FAILED -- see its log"
  fi
done

echo "=== MAP_FAIRE waiting ($(date)) ==="
python - "${DB_FILE}" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
print(" ", c.execute("select count(*) from tasks where task_type='MAP_FAIRE' and status in ('pending','retry_pending')").fetchone()[0])
PY
python -m fair_ocean_agent.cli worker --task-type MAP_FAIRE --until-empty --worker-id "offline-${SLURM_JOB_ID}" --progress-every 50
python - "${DB_FILE}" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
for s, n in c.execute("select status, count(*) from tasks where task_type='MAP_FAIRE' and status not in ('completed','cancelled') group by 1"):
    print(f"  MAP_FAIRE {s}: {n}")
PY

if [ -n "${SNAPSHOT_LABEL:-}" ]; then
  SNAP="data/snapshots/fair_ocean_${SNAPSHOT_LABEL}.db"
  mkdir -p data/snapshots
  need=$(stat -c %s "${DB_FILE}")
  free=$(df --output=avail -B1 data/snapshots | tail -1)
  if [ "${free}" -lt $((need + need / 10)) ]; then
    echo "Not enough space for the copy (${need} bytes needed, ${free} free)." >&2
    exit 4
  fi
  echo "=== copy to ${SNAP} ($(date)) ==="
  cp "${DB_FILE}" "${SNAP}.tmp"
  mv "${SNAP}.tmp" "${SNAP}"
  ls -la "${SNAP}"
  echo "snapshot done: $(date)"
fi

if [ "${RESTART_DISCOVERY:-0}" = "1" ]; then
  ACCOUNT="${SLURM_JOB_ACCOUNT:-191001-364393}"
  NEXT=$(env $(compgen -e | grep '^SLURM_' | sed 's/^/-u /') \
    sbatch --parsable --account="${ACCOUNT}" \
    --export=ALL,STEPS_ONLY=0,CHAIN_INDEX=2,CHAIN_MAX="${CHAIN_MAX:-8}",TASK_TIME_LIMIT="${TASK_TIME_LIMIT:-600}" \
    cluster/run_discovery.sbatch)
  echo "discovery restarted: job ${NEXT}"
fi
echo "Job finished: $(date)"
