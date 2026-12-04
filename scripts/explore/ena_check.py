#!/usr/bin/env python3
"""ENA seed check (2026-12-04): how many of the 14,546 marine-tagged ENA
seed studies (mgnify_paper_seeds.sqlite) are already in a FAIRe export,
and what kind of data the rest are. Read-only; runs locally against the
strict export folder (no main database needed).

A seed counts as in the export when any of its runs (ERR/SRR/DRR) is in
experimentRunMetadata, or its BioProject / ENA study accession is in
projectMetadata project_id. Kind, from the seed's ENA runs:
- community: library_source METAGENOMIC / METATRANSCRIPTOMIC, or
  library_strategy AMPLICON (eDNA / microbiome data);
- single_cell_or_genome: GENOMIC / TRANSCRIPTOMIC etc. of one organism,
  sorted cells, isolates, assemblies;
- no_runs: no runs recorded.

Usage: python scripts/explore/ena_check.py SEED_DB STRICT_DIR OUT_CSV
"""
import collections
import csv
import re
import sqlite3
import sys

csv.field_size_limit(10**9)
seed_db, strict, out_csv = sys.argv[1:4]
RUN = re.compile(r"\b[EDS]RR\d+\b")
PRJ = re.compile(r"\b(PRJ[A-Z]{1,2}\d+|[EDS]RP\d+)\b")

runs_in = set()
with open(f"{strict}/experimentRunMetadata.csv", newline="") as fh:
    for line in fh:
        runs_in.update(RUN.findall(line))
prj_in = set()
for r in csv.DictReader(open(f"{strict}/projectMetadata.csv", newline="")):
    prj_in.update(PRJ.findall(r.get("project_id", "")))
print(f"export: {len(runs_in):,} run accessions, {len(prj_in):,} project accessions")

con = sqlite3.connect(f"file:{seed_db}?mode=ro&immutable=1", uri=True)  # no locking
runs = collections.defaultdict(list)
for acc, sec, run, src, strat in con.execute(
        "select study_accession, secondary_study_accession, run_accession, upper(coalesce(library_source,'')),"
        " upper(coalesce(library_strategy,'')) from ena_runs"):
    runs[acc].append((run, src, strat))
    if sec and sec != acc:
        runs[sec].append((run, src, strat))

COMMUNITY_SRC = {"METAGENOMIC", "METATRANSCRIPTOMIC"}
tally = collections.Counter()
rows = []
for (acc, sec, bp, title, n_samp, n_run, pub) in con.execute(
        "select ena_study_accession, secondary_study_accession, bioproject_accession, study_title,"
        " sample_count, run_count, publication_resolution_status from ena_studies"):
    rr = runs.get(acc) or runs.get(sec) or runs.get(bp) or []
    if not rr:
        kind = "no_runs"
    elif any(s in COMMUNITY_SRC or t == "AMPLICON" for _, s, t in rr):
        kind = "community"
    else:
        kind = "single_cell_or_genome"
    run_hit = sum(run in runs_in for run, _, _ in rr)
    acc_hit = bool({acc, sec, bp} & prj_in)
    status = "in_export" if run_hit or acc_hit else "not_in_export"
    paper = "paper" if (pub or "").startswith("resolved") else "no_paper"
    tally[(kind, status, paper, "studies")] += 1
    tally[(kind, status, paper, "samples")] += n_samp or 0
    tally[(kind, status, paper, "runs")] += n_run or 0
    rows.append([acc, sec, bp, kind, status, paper, pub, n_samp, n_run, run_hit, acc_hit, (title or "")[:200]])

with open(out_csv, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["ena_study", "secondary", "bioproject", "kind", "status", "paper", "publication_status",
                "samples", "runs", "runs_in_export", "accession_in_export", "title"])
    w.writerows(rows)
print("| kind | status | paper | studies | samples | runs |")
print("|---|---|---|---|---|---|")
for key in sorted({k[:3] for k in tally}):
    print("| " + " | ".join(key) + " | " + " | ".join(f"{tally[key + (m,)]:,}" for m in ("studies", "samples", "runs")) + " |")
print("wrote", out_csv)
