#!/usr/bin/env python3
"""Where did a study's samples come from? (2026-12-12; explore.md A2j).
Read-only, opens the database with immutable=1, so it runs on the Morrill
login node while discovery holds the database.

For each study:
- its identifiers by (type, source, relationship_type), with examples
- its Source rows by (source_name, external_identifier): which repository
  record (which BioProject) was fetched for it
- its SAMPLE entities, grouped by the Source that their raw facts came
  from (so: which fetched record brought each sample in), with examples
- its entity_studies links by relationship_type (home vs shared)

Usage (cluster, repo root):
  python scripts/explore/hub_provenance.py data/fair_ocean.db STUDY-4babb3d43c74 STUDY-f52316b7c62e ...
  python scripts/explore/hub_provenance.py data/fair_ocean.db --from-audit study_audit.csv --top 15
"""
import argparse
import csv
import sqlite3


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("studies", nargs="*")
    ap.add_argument("--from-audit", help="study_audit.csv from sample_project_audit.py")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    ids = list(a.studies)
    if a.from_audit:
        rows = list(csv.DictReader(open(a.from_audit, newline="")))
        ids += [r["study_id"] for r in rows[: a.top] if int(r["foreign"] or 0) > 0]
    c = sqlite3.connect(f"file:{a.db}?mode=ro&immutable=1", uri=True)
    for sid in ids:
        st = c.execute("select canonical_status, discovery_trigger, discovery_depth from studies where study_id=?", (sid,)).fetchone()
        print(f"\n===== {sid} {st}")
        print("-- identifiers (type, source, relationship): count, examples")
        for t, src, rel, n, ex in c.execute(
            "select identifier_type, coalesce(source,''), coalesce(relationship_type,''), count(*), "
            "group_concat(identifier_value, ' ') from (select * from external_identifiers where study_id=? "
            "order by identifier_value) group by 1,2,3 order by 4 desc", (sid,)):
            print(f"   {t:28s} {src:34s} {rel:18s} {n:6d}  {' '.join((ex or '').split()[:4])}")
        print("-- sources (name, external_identifier): count")
        for name, ext, n in c.execute(
            "select source_name, external_identifier, count(*) from sources where study_id=? group by 1,2 order by 3 desc limit 25", (sid,)):
            print(f"   {name:24s} {str(ext)[:60]:60s} {n}")
        print("-- sample entities by the source their facts came from: samples, examples")
        for name, ext, n, ex in c.execute(
            """select s.source_name, s.external_identifier, count(distinct e.entity_id),
                      group_concat(distinct e.external_identifier)
               from entities e join raw_facts f on f.entity_id = e.entity_id
               left join sources s on s.source_id = f.source_id
               where e.study_id=? and e.entity_level='sample'
               group by 1,2 order by 3 desc limit 25""", (sid,)):
            print(f"   {str(name):24s} {str(ext)[:50]:50s} {n:6d}  {' '.join((ex or '').split(',')[:3])}")
        print("-- entity_studies links: relationship_type: count")
        for rel, n in c.execute(
            "select coalesce(relationship_type,''), count(*) from entity_studies where study_id=? group by 1", (sid,)):
            print(f"   {rel:30s} {n}")


if __name__ == "__main__":
    main()
