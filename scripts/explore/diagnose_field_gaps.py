#!/usr/bin/env python3
"""Why are sample and study fields missing in the export? (2026-12-15,
explore.md A2m). Read-only (mode=ro&immutable=1): run on a snapshot.

Inputs (from the field audit of export faire_2026-12-relink):
  cluster/field_audit/bare_samples_2026-12-15.csv.gz  samp_name, study:
      222,853 exported samples with no filled field at all
  cluster/field_audit/gap_studies_2026-12-15.csv  study_id, gap: full-text
      studies with no assay_type, metabarcoding studies with no
      target_gene / target_subfragment / primer sequence
Writes to OUT:
  bare_studies.csv   one row per study holding a bare sample: title,
                     status, created, discovery tasks (status, attempts,
                     error), sources by name, identifiers by type,
                     entities by level, raw facts by source and level
  bare_sample_facts.csv  for 3,000 random bare samples: the entity (home,
                     created), its links, and its raw facts by source /
                     fact type
  gap_study_facts.csv  for the gap studies: every non-sample raw fact
                     (fact type, value, method, source), plus a count of
                     sample-level library_strategy / library_source values
  gap_study_tasks.csv  for the gap studies: EXTRACT_TEXT_FACTS and
                     DISCOVER_IDENTIFIERS status, and the full-text sources
Usage (login node is fine; every lookup goes through an index):
  python scripts/explore/diagnose_field_gaps.py data/snapshots/fair_ocean_relink-2026-12-14.db \
      data/audits/field_gaps_2026-12-15
"""
from __future__ import annotations

import csv
import gzip
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

BARE = "cluster/field_audit/bare_samples_2026-12-15.csv.gz"
GAPS = "cluster/field_audit/gap_studies_2026-12-15.csv"
TASKS = ("DISCOVER_IDENTIFIERS", "EXTRACT_TEXT_FACTS", "MAP_FAIRE")


def fmt(counter) -> str:
    return " ".join(f"{k}={v}" for k, v in sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0]))))


def tasks_of(c, sid):
    out = []
    for t, st, n, err, comp in c.execute(
            "select task_type, status, attempt_count, substr(coalesce(last_error,''),1,160), coalesce(completed_at,'') "
            "from tasks where study_id = ? order by created_at", (sid,)):
        if t in TASKS:
            out.append(f"{t}:{st}:{n}:{str(comp)[:19]}:{err.replace(chr(10), ' ')}")
    return " || ".join(out)


def main() -> None:
    db, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)

    bare = list(csv.DictReader(gzip.open(BARE, "rt", newline="")))
    studies = sorted({r["study"] for r in bare})
    per_study_bare = Counter(r["study"] for r in bare)
    print(f"{len(bare):,} bare samples in {len(studies):,} studies", flush=True)

    with (out / "bare_studies.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "bare_samples", "title", "marine_relevance_status", "canonical_status", "created_at",
                    "discovery_trigger", "tasks", "sources", "identifiers", "entities", "raw_facts"])
        for i, sid in enumerate(studies, 1):
            row = c.execute("select coalesce(title,''), marine_relevance_status, canonical_status, created_at, "
                            "coalesce(discovery_trigger,'') from studies where study_id = ?", (sid,)).fetchone() or ("",) * 5
            src = Counter(dict(c.execute("select source_name, count(*) from sources where study_id = ? group by 1", (sid,))))
            ids = Counter({f"{t}/{s}{'*' if p else ''}": n for t, s, p, n in c.execute(
                "select identifier_type, coalesce(source,''), is_primary, count(*) from external_identifiers "
                "where study_id = ? group by 1,2,3", (sid,))})
            ents = Counter(dict(c.execute("select entity_level, count(*) from entities where study_id = ? group by 1", (sid,))))
            facts = Counter({f"{s}/{lvl}": n for s, lvl, n in c.execute(
                "select coalesce(s.source_name, rf.extraction_method, ''), coalesce(rf.entity_level,''), count(*) "
                "from raw_facts rf left join sources s on s.source_id = rf.source_id where rf.study_id = ? group by 1,2", (sid,))})
            w.writerow([sid, per_study_bare[sid], row[0][:150], row[1], row[2], str(row[3])[:19], row[4],
                        tasks_of(c, sid), fmt(src), fmt(ids), fmt(ents), fmt(facts)])
            if i % 500 == 0:
                print(f"  {i:,} / {len(studies):,} studies", flush=True)

    random.seed(1)
    pick = random.sample(bare, min(3000, len(bare)))
    with (out / "bare_sample_facts.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["accession", "export_study", "entity_id", "home_study", "created_at", "links", "n_facts",
                    "facts_by_source", "fact_types", "children"])
        for r in pick:
            e = c.execute("select entity_id, study_id, created_at from entities where entity_level = 'sample' "
                          "and external_identifier = ?", (r["samp_name"],)).fetchone()
            if e is None:
                w.writerow([r["samp_name"], r["study"], "", "", "", "", 0, "", "", ""])
                continue
            eid = e[0]
            links = " ".join(f"{s}:{t}" for s, t in c.execute(
                "select study_id, coalesce(relationship_type,'') from entity_studies where entity_id = ?", (eid,)))
            by_src, types = Counter(), Counter()
            for s, ft in c.execute("select coalesce(s.source_name, rf.extraction_method, ''), coalesce(rf.fact_type_candidate,'') "
                                   "from raw_facts rf left join sources s on s.source_id = rf.source_id where rf.entity_id = ?", (eid,)):
                by_src[s] += 1
                types[ft] += 1
            kids = Counter(lvl for (lvl,) in c.execute("select entity_level from entities where parent_entity_id = ?", (eid,)))
            w.writerow([r["samp_name"], r["study"], eid, e[1], str(e[2])[:19], links, sum(by_src.values()),
                        fmt(by_src), fmt(types)[:600], fmt(kids)])
    print("bare_sample_facts.csv done", flush=True)

    gaps = defaultdict(list)
    for r in csv.DictReader(open(GAPS, newline="")):
        gaps[r["study_id"]].append(r["gap"])
    with (out / "gap_study_facts.csv").open("w", newline="") as fh, (out / "gap_study_tasks.csv").open("w", newline="") as th:
        w, tw = csv.writer(fh), csv.writer(th)
        w.writerow(["study_id", "gaps", "fact_type", "raw_field_name", "raw_value", "extraction_method", "source",
                    "entity_level", "review_status"])
        tw.writerow(["study_id", "gaps", "title", "tasks", "sources", "library_strategy", "library_source"])
        for i, (sid, g) in enumerate(sorted(gaps.items()), 1):
            gtxt = "|".join(g)
            for ft, rn, rv, m, s, lvl, rs in c.execute(
                    "select coalesce(rf.fact_type_candidate,''), coalesce(rf.raw_field_name,''), substr(coalesce(rf.raw_value,''),1,300), "
                    "coalesce(rf.extraction_method,''), coalesce(s.source_name,''), coalesce(rf.entity_level,''), rf.review_status "
                    "from raw_facts rf left join sources s on s.source_id = rf.source_id "
                    "where rf.study_id = ? and coalesce(rf.entity_level,'') not in ('sample','sequencing_run','experiment_run')", (sid,)):
                w.writerow([sid, gtxt, ft, rn, rv.replace("\n", " "), m, s, lvl, rs])
            title = (c.execute("select coalesce(title,'') from studies where study_id = ?", (sid,)).fetchone() or ("",))[0]
            src = Counter(dict(c.execute("select source_name, count(*) from sources where study_id = ? group by 1", (sid,))))
            ls = Counter(dict(c.execute("select raw_value, count(*) from raw_facts where study_id = ? "
                                        "and (fact_type_candidate || '') = 'library_strategy' group by 1", (sid,))))
            lsrc = Counter(dict(c.execute("select raw_value, count(*) from raw_facts where study_id = ? "
                                          "and (fact_type_candidate || '') = 'library_source' group by 1", (sid,))))
            tw.writerow([sid, gtxt, title[:150], tasks_of(c, sid), fmt(src), fmt(ls), fmt(lsrc)])
            if i % 200 == 0:
                print(f"  {i:,} / {len(gaps):,} gap studies", flush=True)
    print(f"done: {out}", flush=True)


if __name__ == "__main__":
    main()
