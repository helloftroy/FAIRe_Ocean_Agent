#!/usr/bin/env python3
"""Why are samples still foreign after the rehome? (2026-12-14, explore.md A2l)
Read-only (mode=ro&immutable=1): run on the snapshot, not the live database.

Input: the foreign rows of the per-sample audit of the rehome export
(cluster/rehome/foreign_after_rehome_2026-12-14.csv: samp_name, home_study,
true_projects). Writes to OUT:
  entities.csv  one row per sample entity: its home (entities.study_id) and
                every entity_studies link (study:relationship_type)
  holders.csv   every study holding one of the real projects: source,
                is_primary, identifier created_at, study status and title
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
        for eid, sid, acc, root in c.execute(
                f"select entity_id, study_id, external_identifier, coalesce(root_study_id,'') from entities "
                f"where entity_level = 'sample' and external_identifier in ({q})", ch):
            ents.setdefault(acc, []).append([eid, sid, root, []])
    by_eid = {e[0]: e for es in ents.values() for e in es}
    for ch in chunks(by_eid):
        q = ",".join("?" * len(ch))
        for eid, sid, rel in c.execute(
                f"select entity_id, study_id, coalesce(relationship_type,'') from entity_studies where entity_id in ({q})", ch):
            by_eid[eid][3].append(f"{sid}:{rel}")
    with (out / "entities.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["accession", "entity_id", "home_study", "root_study", "links"])
        for acc in accs:
            for eid, sid, root, links in ents.get(acc, [["", "", "", []]]):
                w.writerow([acc, eid, sid, root, " ".join(sorted(links))])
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


if __name__ == "__main__":
    main()
