#!/usr/bin/env python3
"""How far do the two leaks reach? (2026-12-14, explore.md A2l)
Read-only (mode=ro&immutable=1): run on the snapshot.

1. Resurrected samples: sample entities that exist now although
   curation_exclusions says they were deleted (any run: November curation,
   rehome); entity_studies links that exist again after an 'unlinked'
   exclusion for the same study. Cause: MAP_FAIRE's
   materialize_legacy_experiment_runs rebuilds a sample from a leftover
   sequencing run's facts.
2. Sample/run-level identifiers by type and source (the hub refill path).
Writes OUT/resurrected.csv (one row per resurrected sample or link) and
prints the counts.
Usage:
  python scripts/explore/count_leaks.py data/snapshots/fair_ocean_rehome-2026-12-12.db data/audits/leaks_2026-12-14
"""
from __future__ import annotations

import collections
import csv
import sqlite3
import sys
import time
from pathlib import Path

SAMPLE_RUN_TYPES = ("biosample_accession", "sra_sample_accession", "sra_run_accession", "sra_experiment_accession",
                    "sra_submission_accession", "ena_sample_accession", "ena_run_accession", "ena_experiment_accession")


def main() -> None:
    db, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    t0 = time.time()

    excl = collections.defaultdict(list)  # accession -> [(action, study, run_label, created)]
    for acc, action, sid, label, created in c.execute(
            "select accession, action, coalesce(study_id,''), coalesce(run_label,''), created_at from curation_exclusions "
            "where level = 'sample' and action in ('deleted', 'unlinked') and coalesce(accession,'') != ''"):
        excl[acc].append((action, sid, label, str(created)))
    print(f"sample exclusions: {sum(map(len, excl.values())):,} rows for {len(excl):,} accessions ({time.time() - t0:.0f}s)",
          flush=True)

    accs = list(excl)
    rows = []
    for i in range(0, len(accs), 500):
        ch = accs[i:i + 500]
        q = ",".join("?" * len(ch))
        ents = {acc: (eid, sid, str(cr)) for eid, sid, acc, cr in c.execute(
            f"select entity_id, study_id, external_identifier, created_at from entities "
            f"where entity_level = 'sample' and external_identifier in ({q})", ch)}
        links = collections.defaultdict(dict)
        if ents:
            eq = ",".join("?" * len(ents))
            for eid, sid, cr in c.execute(
                    f"select entity_id, study_id, created_at from entity_studies where entity_id in ({eq})",
                    [e[0] for e in ents.values()]):
                links[eid][sid] = str(cr)
        for acc in ch:
            if acc not in ents:
                continue
            eid, home, created = ents[acc]
            for action, sid, label, when in excl[acc]:
                if action == "deleted" and created > when:
                    rows.append([acc, eid, home, created, "deleted", sid, label, when])
                elif action == "unlinked" and sid in links[eid] and links[eid][sid] > when:
                    rows.append([acc, eid, sid, links[eid][sid], "unlinked", sid, label, when])
    with (out / "resurrected.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["accession", "entity_id", "study_now", "created_now", "excluded_as", "excluded_from", "run_label",
                    "excluded_at"])
        w.writerows(rows)
    by = collections.Counter((r[4], r[6]) for r in rows)
    print(f"resurrected: {len({r[0] for r in rows}):,} samples ({time.time() - t0:.0f}s)")
    for (action, label), n in sorted(by.items(), key=lambda kv: -kv[1]):
        print(f"  {n:,}  {action}  {label}")

    print("sample/run-level identifiers by type and source:", flush=True)
    t = ",".join("?" * len(SAMPLE_RUN_TYPES))
    for typ, src, n, ns in c.execute(
            f"select identifier_type, coalesce(source,''), count(*), count(distinct study_id) from external_identifiers "
            f"where identifier_type in ({t}) group by 1, 2 order by 3 desc", SAMPLE_RUN_TYPES):
        print(f"  {n:>10,}  {ns:>6,} studies  {typ}  {src}")
    print(f"done ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
