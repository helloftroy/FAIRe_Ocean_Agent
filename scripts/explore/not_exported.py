#!/usr/bin/env python3
"""Every database study that is not in a FAIRe export, with why
(2026-12-04: 10,100 studies in the database, 6,880 in faire_2026-12-04).

Read-only. One row per missing study: title, relevance / canonical
status, the not-marine curation reason (curation_exclusions, written by
scripts/apply_curation.py), homed and linked samples/runs, FAIRe values,
and the export rule that skips it:
- merged: folded into another study;
- not_marine: marine_relevance_status = not_relevant;
- analysis_only: linked to other studies' samples/runs, homes none;
- nothing_mapped: no project_id and no study-wide FAIRe value;
- other: none of the above. On the 12-04 export these are the paper-only
  studies the old analysis-only rule dropped (fixed 2026-12-04).

Usage: python scripts/explore/not_exported.py DB_FILE PROJECT_METADATA_CSV OUT_CSV
"""
import csv
import sqlite3
import sys

csv.field_size_limit(10**9)
db, project_csv, out_csv = sys.argv[1:4]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)  # no locking: plain mode=ro fails with "locking protocol" on the cluster filesystem
exported = {r["internal_study_id"] for r in csv.DictReader(open(project_csv, newline=""))}
SHARE = "('sample','experiment_run','sequencing_run')"


def counts(sql: str) -> dict[str, int]:
    return dict(con.execute(sql).fetchall())


homed = counts(f"select study_id, count(*) from entities where entity_level in {SHARE} group by study_id")
linked = counts(f"""select es.study_id, count(*) from entity_studies es join entities e on e.entity_id = es.entity_id
                    where e.entity_level in {SHARE} group by es.study_id""")
sv_wide = counts("""select study_id, count(*) from standardized_values where target_schema = 'faire'
                    and entity_id is null and standardized_value is not null and standardized_value != ''
                    group by study_id""")
accessions = counts("select study_id, count(*) from external_identifiers group by study_id")
reasons = {}
for sid, rule, reason in con.execute("select study_id, rule, reason from curation_exclusions where level = 'study'"):
    reasons[sid] = f"{rule}: {reason}"

rows = []
for sid, title, rel, canon in con.execute(
        "select study_id, title, marine_relevance_status, canonical_status from studies"):
    if sid in exported:
        continue
    if canon == "merged":
        why = "merged"
    elif rel == "not_relevant":
        why = "not_marine"
    elif linked.get(sid) and not homed.get(sid):
        why = "analysis_only"
    elif not sv_wide.get(sid) and not accessions.get(sid):
        why = "nothing_mapped"
    else:
        why = "other"
    rows.append([sid, why, rel, canon, homed.get(sid, 0), linked.get(sid, 0), sv_wide.get(sid, 0),
                 accessions.get(sid, 0), reasons.get(sid, ""), (title or "").replace("\n", " ")[:300]])

with open(out_csv, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["study_id", "why", "relevance", "canonical_status", "homed_samples_runs", "linked_samples_runs",
                "faire_values_study_wide", "external_identifiers", "curation_reason", "title"])
    w.writerows(rows)
tally = {}
for r in rows:
    tally[r[1]] = tally.get(r[1], 0) + 1
print(f"{len(rows):,} studies not in the export:", tally)
print("wrote", out_csv)
