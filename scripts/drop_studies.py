#!/usr/bin/env python3
"""Take obviously non-marine studies out (2026-12-15, explore.md A2q).

User decision: spend no more time on medical, food, farm-animal, crop,
soil and engineered studies; mapping a large one takes hours. Input: a
reviewed CSV (study_id, title, reason), e.g. curation/drop_studies_2026-12-15.csv.

For each listed study:
  1. marine_relevance_status -> not_relevant (the export skips it, and
     MAP_FAIRE / remap_all now skip it too);
  2. its waiting tasks are cancelled (MAP_FAIRE, DISCOVER_IDENTIFIERS,
     DISCOVER_CITING_STUDIES, EXTRACT_TEXT_FACTS, CHECK_COMPONENT_SETTLED,
     REFRESH_STUDY_SOURCES);
  3. every sample linked to it that is also linked to a study we keep is
     moved off it: re-homed to a kept study if the dropped one was its home,
     and its link to the dropped study removed, with its runs, facts and
     relationships (relink_samples.apply_plan; curation_exclusions record
     "rehomed"/"unlinked", so discovery never links it back). A marine
     study never loses a sample this way. Samples linked only to dropped
     or not_relevant studies are left as they are (never exported).
Dry run unless --apply (writes the plan to OUT either way).

Usage: python scripts/drop_studies.py --db DB --studies CSV --out DIR [--apply]
"""
from __future__ import annotations

import argparse
import collections
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from relink_samples import apply_plan, chunks, qmarks  # noqa: E402

CANCEL_TYPES = ("MAP_FAIRE", "DISCOVER_IDENTIFIERS", "DISCOVER_CITING_STUDIES", "EXTRACT_TEXT_FACTS",
                "CHECK_COMPONENT_SETTLED", "REFRESH_STUDY_SOURCES")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--studies", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--run-label", default="drop-studies-2026-12-15")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    uri = f"file:{a.db}" + ("" if a.apply else "?mode=ro&immutable=1")
    conn = sqlite3.connect(uri, uri=True)
    drop = {r["study_id"]: r for r in csv.DictReader(open(a.studies, newline=""))}
    present = {s for ch in chunks(drop) for (s,) in conn.execute(
        f"select study_id from studies where study_id in ({qmarks(ch)})", ch)}
    print(f"{len(drop)} studies listed, {len(present)} in the database", flush=True)
    not_relevant = {s for (s,) in conn.execute("select study_id from studies where marine_relevance_status = 'not_relevant'")}
    gone = set(present) | not_relevant

    # samples linked to a dropped study, with all their links
    ents = collections.defaultdict(set)
    for ch in chunks(sorted(present)):
        for eid, in conn.execute(f"select distinct es.entity_id from entity_studies es join entities e on e.entity_id = es.entity_id "
                                 f"where +es.study_id in ({qmarks(ch)}) and e.entity_level = 'sample'", ch):
            ents[eid]
    info = {}
    for ch in chunks(sorted(ents)):
        for eid, acc, home in conn.execute(f"select entity_id, external_identifier, study_id from entities "
                                           f"where entity_id in ({qmarks(ch)})", ch):
            info[eid] = (acc or "", home)
        for eid, sid in conn.execute(f"select entity_id, study_id from entity_studies where entity_id in ({qmarks(ch)})", ch):
            ents[eid].add(sid)
    plan, left = [], 0
    for eid, links in sorted(ents.items()):
        acc, home = info[eid]
        kept = sorted(links - gone)
        if not kept:
            left += 1
            continue
        remove = sorted(links & set(present))
        to = home if home in kept else kept[0]
        plan.append({"accession": acc, "entity_id": eid, "kind": "drop_study", "from_home": home, "to_home": to,
                     "remove": " ".join(remove), "keep": " ".join(kept), "project": ""})
    tasks = collections.Counter()
    for ch in chunks(sorted(present)):
        for t, n in conn.execute(f"select task_type, count(*) from tasks where +study_id in ({qmarks(ch)}) "
                                 f"and status in ('pending','retry_pending') group by 1", ch):
            tasks[t] += n
    rehome = sum(1 for p in plan if p["to_home"] != p["from_home"])
    print(f"samples linked to them: {len(ents):,}; moved off (also in a kept study): {len(plan):,} "
          f"({rehome:,} re-homed, {len(plan) - rehome:,} only unlinked); left with dropped studies only: {left:,}")
    print("waiting tasks to cancel:", dict(tasks))
    with (out / "plan.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["accession", "entity_id", "kind", "from_home", "to_home", "remove", "keep", "project"])
        w.writeheader()
        w.writerows(plan)
    with (out / "studies.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "in_db", "samples_linked", "reason", "title"])
        per = collections.Counter(s for links in ents.values() for s in links if s in present)
        for s, r in drop.items():
            w.writerow([s, s in present, per.get(s, 0), r["reason"], r["title"]])
    if not a.apply:
        print(f"dry run: nothing written; plan in {out}")
        return
    if plan:
        apply_plan(conn, plan, [], a.run_label)
    for ch in chunks(sorted(present)):
        conn.execute(f"update studies set marine_relevance_status = 'not_relevant' where study_id in ({qmarks(ch)})", ch)
        n = conn.execute(f"update tasks set status = 'cancelled' where +study_id in ({qmarks(ch)}) "
                         f"and status in ('pending','retry_pending') and task_type in ({qmarks(CANCEL_TYPES)})",
                         (*ch, *CANCEL_TYPES)).rowcount
        tasks["cancelled"] += n
    conn.commit()
    print(f"applied: {len(present)} studies not_relevant, {tasks['cancelled']:,} tasks cancelled, {len(plan):,} samples moved off")


if __name__ == "__main__":
    main()
