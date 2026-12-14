#!/usr/bin/env python3
"""Why are samples still foreign after the rehome? (2026-12-14, explore.md A2l)
Read-only (mode=ro&immutable=1): run on the snapshot, not the live database.

Input: the foreign rows of the per-sample audit of the rehome export
(cluster/rehome/foreign_after_rehome_2026-12-14.csv: samp_name, home_study,
true_projects). Writes to OUT:
  entities.csv  one row per sample entity: its home (entities.study_id),
                created_at, and every entity_studies link
                (study:relationship_type:created_at)
  holders.csv   every study holding one of the real projects: source,
                is_primary, identifier created_at, study status and title
  home_identifiers.csv  for each home study of a foreign sample: its
                identifiers grouped by type, source, is_primary (count,
                first and last created_at), and how many of its foreign
                samples were created before / after the rehome cleanup
Usage (login node is fine, all lookups are indexed):
  python scripts/explore/diagnose_foreign_samples.py data/snapshots/fair_ocean_rehome-2026-12-12.db \
      cluster/rehome/foreign_after_rehome_2026-12-14.csv data/audits/foreign_diagnosis_2026-12-14
"""
from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

PROJECT_TYPES = ("bioproject_accession", "ena_study_accession", "sra_study_accession")


def chunks(xs, n=500):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def main() -> None:
    db, rows_csv, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    rows = list(csv.DictReader(open(rows_csv, newline="")))
    accs = sorted({r["samp_name"] for r in rows})
    prjs = sorted({p for r in rows for p in r["true_projects"].split()})
    print(f"{len(accs):,} samples, {len(prjs):,} projects", flush=True)

    ents = {}
    for ch in chunks(accs):
        q = ",".join("?" * len(ch))
        for eid, sid, acc, root, created in c.execute(
                f"select entity_id, study_id, external_identifier, coalesce(root_study_id,''), created_at from entities "
                f"where entity_level = 'sample' and external_identifier in ({q})", ch):
            ents.setdefault(acc, []).append([eid, sid, root, [], str(created)])
    by_eid = {e[0]: e for es in ents.values() for e in es}
    for ch in chunks(by_eid):
        q = ",".join("?" * len(ch))
        for eid, sid, rel, created in c.execute(
                f"select entity_id, study_id, coalesce(relationship_type,''), created_at from entity_studies "
                f"where entity_id in ({q})", ch):
            by_eid[eid][3].append(f"{sid}:{rel}:{str(created).replace(' ', 'T')}")
    with (out / "entities.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["accession", "entity_id", "home_study", "root_study", "created_at", "links"])
        for acc in accs:
            for eid, sid, root, links, created in ents.get(acc, [["", "", "", [], ""]]):
                w.writerow([acc, eid, sid, root, created, " ".join(sorted(links))])
    print(f"entities.csv: {len(by_eid):,} entities for {len(ents):,} of {len(accs):,} samples", flush=True)

    n = 0
    with (out / "holders.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["project", "study_id", "identifier_type", "source", "is_primary", "relationship_type",
                    "identifier_created", "marine_relevance_status", "canonical_status", "study_created", "title"])
        t = ",".join("?" * len(PROJECT_TYPES))
        for ch in chunks(prjs):
            q = ",".join("?" * len(ch))
            for r in c.execute(
                    f"select ei.identifier_value, ei.study_id, ei.identifier_type, coalesce(ei.source,''), ei.is_primary, "
                    f"coalesce(ei.relationship_type,''), ei.created_at, s.marine_relevance_status, s.canonical_status, "
                    f"s.created_at, substr(coalesce(s.title,''), 1, 120) from external_identifiers ei "
                    f"join studies s on s.study_id = ei.study_id "
                    f"where ei.identifier_type in ({t}) and ei.identifier_value in ({q})", (*PROJECT_TYPES, *ch)):
                w.writerow(r)
                n += 1
    print(f"holders.csv: {n:,} rows", flush=True)

    # the rehome cleanup ran 2026-12-12 ~22:07 (job 96949)
    cut = "2026-12-12 22:07"
    homes = {}
    for e in by_eid.values():
        h = homes.setdefault(e[1], [0, 0])
        h[0 if e[4] < cut else 1] += 1
    with (out / "home_identifiers.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "foreign_before_cleanup", "foreign_after_cleanup", "identifier_type", "source",
                    "is_primary", "n", "first_created", "last_created"])
        for ch in chunks(homes):
            q = ",".join("?" * len(ch))
            for sid, typ, src, prim, k, first, last in c.execute(
                    f"select study_id, identifier_type, coalesce(source,''), is_primary, count(*), min(created_at), "
                    f"max(created_at) from external_identifiers where study_id in ({q}) "
                    f"group by study_id, identifier_type, coalesce(source,''), is_primary", ch):
                w.writerow([sid, *homes[sid], typ, src, prim, k, first, last])
    late = sum(h[1] for h in homes.values())
    print(f"home_identifiers.csv: {len(homes):,} home studies; foreign samples created after the cleanup: {late:,}",
          flush=True)


if __name__ == "__main__":
    main()
