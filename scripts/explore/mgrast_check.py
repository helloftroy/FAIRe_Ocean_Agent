#!/usr/bin/env python3
"""MG-RAST quick check (2026-12-04): why do 0 studies in the main database
have MG-RAST as their seed source? Read-only on both databases.

For each MG-RAST paper seed (mgrast_paper_seeds.sqlite, table paper_seeds):
- does mgrast_seeds_to_csv.py write it (it skips seeds with no DOI, PMID or
  paper title)?
- is it already in the main database under another source, matched by
  MG-RAST project id, BioProject or DOI?
Also counts MG-RAST project ids already on main-database studies, and the
samples MG-RAST scraped for these seeds.

Usage: python scripts/explore/mgrast_check.py MAIN_DB MGRAST_DB OUT_CSV
"""
import collections
import csv
import sqlite3
import sys

main_db, mg_db, out_csv = sys.argv[1:4]
main = sqlite3.connect(f"file:{main_db}?mode=ro&immutable=1", uri=True)  # no locking: plain mode=ro fails with "locking protocol" on the cluster filesystem
mg = sqlite3.connect(f"file:{mg_db}?mode=ro&immutable=1", uri=True)  # no locking: plain mode=ro fails with "locking protocol" on the cluster filesystem
mg.row_factory = sqlite3.Row

ids = collections.defaultdict(dict)  # identifier_type -> value(lower) -> study_id
for t, v, s in main.execute("""select identifier_type, identifier_value, study_id from external_identifiers
                               where identifier_type in ('mgrast_project_id', 'bioproject_accession', 'doi')"""):
    ids[t][(v or "").strip().lower()] = s
print("main DB studies with an MG-RAST project id:", len(set(ids["mgrast_project_id"].values())))

samples = dict(mg.execute("select mgrast_project_id, count(*) from mgrast_samples group by mgrast_project_id").fetchall())
seeds = mg.execute("select * from paper_seeds").fetchall()
cols = seeds[0].keys() if seeds else []
print("paper_seeds columns:", list(cols))
tally = collections.Counter()
rows = []
for r in seeds:
    g = lambda k: (r[k] if k in cols and r[k] else "")  # noqa: E731
    project = g("native_project_accession") or g("source_project_id") or g("source_study_id")
    doi, bp = g("primary_doi").lower(), g("bioproject_accession")
    written = bool(doi or g("primary_pmid") or g("primary_paper_title"))
    match = ""
    for kind, key in (("mgrast_project_id", project.lower()), ("bioproject_accession", bp.lower()), ("doi", doi)):
        if key and key in ids[kind]:
            match = f"{kind}:{ids[kind][key]}"
            break
    n_samples = samples.get(project, 0)
    tally[("written_to_seed_csv" if written else "skipped_no_paper", "in_main_db" if match else "not_in_main_db")] += 1
    tally["samples_all"] += n_samples
    if not match:
        tally["samples_not_in_main_db"] += n_samples
    rows.append([project, bp, doi, written, match, n_samples, g("study_title")[:200]])

with open(out_csv, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["mgrast_project", "bioproject", "doi", "written_to_seed_csv", "main_db_match", "mgrast_samples", "title"])
    w.writerows(rows)
for k, v in sorted(tally.items(), key=str):
    print(k, v)
print("wrote", out_csv)
