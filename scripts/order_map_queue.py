#!/usr/bin/env python3
"""Order the MAP_FAIRE queue smallest study first, and park stuck studies
(2026-12-02: one study ran for 6 h while ~3,000 small ones waited).
Replaces the 2026-11-20 version (same sample-count ordering, which was a
manual dry-run/--apply tool); this one also parks stuck studies and runs
inside cluster/run_load_rerun.sbatch.

  --park-running  MAP_FAIRE tasks still 'claimed'/'running' (left by a
                  cancelled or killed worker, or over the time limit) go to
                  manual_review_required, so they are not retried in this
                  pass; map them separately afterwards.
  (always)        pending/retry_pending MAP_FAIRE tasks get priority
                  100 + the study's linked sample count (entity_studies;
                  the worker takes the lowest priority first).
  --unpark        put the parked studies, and any left 'running' by a
                  cancelled worker, back in the queue.
  --report        only print the queue by size and the parked studies.

Writes the tasks table only. Run it only when no worker is running
(cluster/run_load_rerun.sbatch with RESUME=1 does that before the worker).
Usage: python scripts/order_map_queue.py DB_FILE [--park-running | --unpark] [--report]
"""
from __future__ import annotations

import argparse
import sqlite3

PARKED = "parked 2026-12: over the time limit or left running by a stopped worker; map separately"
BUCKETS = [(0, 100), (100, 1_000), (1_000, 10_000), (10_000, 10**12)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--park-running", action="store_true")
    ap.add_argument("--unpark", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    conn = sqlite3.connect(a.db, timeout=600)
    if a.park_running and not a.report:
        rows = conn.execute("select task_id, study_id from tasks where task_type='MAP_FAIRE' "
                            "and status in ('claimed','running')").fetchall()
        conn.executemany("update tasks set status='manual_review_required', last_error=? where task_id=?",
                         [(PARKED, t) for t, _ in rows])
        conn.commit()
        print(f"parked {len(rows)}: {', '.join(s for _, s in rows)}")
    if a.unpark and not a.report:
        n = conn.execute("update tasks set status='pending', attempt_count=0 where task_type='MAP_FAIRE' "
                         "and (status in ('claimed','running') or (status='manual_review_required' "
                         "and last_error like 'parked 2026-12%'))").rowcount
        conn.commit()
        print(f"unparked {n}")
    pending = conn.execute("select task_id, study_id from tasks where task_type='MAP_FAIRE' "
                           "and status in ('pending','retry_pending')").fetchall()
    size = dict(conn.execute(
        "select es.study_id, count(*) from entity_studies es join entities e using (entity_id) "
        "where e.entity_level='sample' group by es.study_id"))
    if not a.report:
        conn.executemany("update tasks set priority=? where task_id=?",
                         [(100 + size.get(s, 0), t) for t, s in pending])
        conn.commit()
    print(f"{len(pending)} MAP_FAIRE tasks queued, smallest first. By linked samples per study:")
    for lo, hi in BUCKETS:
        n = sum(1 for _, s in pending if lo <= size.get(s, 0) < hi)
        print(f"  {lo:>6,}-{hi if hi < 10**12 else '':<7} {n:>5}")
    parked = conn.execute("select study_id, last_error from tasks where task_type='MAP_FAIRE' "
                          "and status='manual_review_required'").fetchall()
    print(f"parked / manual review: {len(parked)}")
    for s, e in parked:
        print(f"  {s}  {size.get(s, '')}  {(e or '')[:80]}")


if __name__ == "__main__":
    main()
