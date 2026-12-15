#!/bin/bash
# Map every study whose metadata was fetched but never mapped (2026-12-15,
# explore.md A2p). Field-gaps diagnostic: 217,235 exported samples showed no
# metadata although their study's discovery had completed and the BioSample
# facts were in the database; MAP_FAIRE had never been queued, because their
# connected component never settled (stalled settle checks never queued it;
# fixed in settle_handlers.py in the same commit).
# Runs inside a discovery job:
#   git pull
#   cp cluster/db_steps/map_unmapped_2026-12-15.sh data/db_steps/pending/
# Picks: non-merged studies with raw facts, no MAP_FAIRE task that completed
# or is waiting, and no DISCOVER_IDENTIFIERS still in flight. remap_all.py
# then settles their components and queues MAP_FAIRE (front of the queue).
set -euo pipefail
OUT=data/audits/map_unmapped_2026-12-15
mkdir -p "${OUT}"
DB_FILE="${FAIR_OCEAN_DATABASE_URL#sqlite:///}"
START=$(date -u +"%Y-%m-%d %H:%M:%S")

echo "=== find unmapped studies ($(date)) ==="
python - "${DB_FILE}" "${OUT}/studies.txt" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
mapped = {s for (s,) in c.execute(
    "select distinct study_id from tasks where task_type = 'MAP_FAIRE' "
    "and status in ('completed','pending','retry_pending','claimed','running')")}
in_flight = {s for (s,) in c.execute(
    "select distinct study_id from tasks where task_type = 'DISCOVER_IDENTIFIERS' "
    "and status in ('pending','retry_pending','claimed','running')")}
studies = [s for (s,) in c.execute("select study_id from studies where canonical_status != 'merged' "
                                                     "and marine_relevance_status != 'not_relevant'")
           if s not in mapped and s not in in_flight]
with_facts = [s for s in studies
              if c.execute("select 1 from raw_facts where study_id = ? limit 1", (s,)).fetchone()]
open(sys.argv[2], "w").write("".join(f"{s}\n" for s in sorted(with_facts)))
print(f"{len(studies):,} studies with no MAP_FAIRE and no discovery in flight; {len(with_facts):,} have facts -> {sys.argv[2]}")
EOF

echo "=== queue MAP_FAIRE ($(date)) ==="
python scripts/remap_all.py --label map-unmapped-2026-12-15 --studies "${OUT}/studies.txt"
python - "${DB_FILE}" "${START}" <<'EOF'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n = c.execute("update tasks set priority = priority - 6000 where task_type = 'MAP_FAIRE' "
              "and status in ('pending','retry_pending') and created_at >= ?", (sys.argv[2],)).rowcount
c.commit()
print(f"{n} MAP_FAIRE tasks moved to the front")
EOF
echo "map unmapped done: $(date)"
