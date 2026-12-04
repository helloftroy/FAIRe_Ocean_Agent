#!/usr/bin/env python3
"""Choose the MG-RAST projects to add (2026-12-04, user: add the
marine/freshwater ones). Read-only on the MG-RAST staging database.

Per paper seed, each MG-RAST sample is classified with the curation rules
(scripts/marine_audit.classify_sample) on its own environment fields, in
this order: material, env_medium, feature, the local-scale env field,
biome, env_broad_scale, sample_type, then sample name + description. A
project is kept when any sample reads marine or freshwater, or, when no
sample categorizes at all, when its titles read marine/freshwater
(marine_audit.text_category). Everything else is left out.

Writes OUT_CSV (one row per seed: decision, sample categories, BioProject)
and prints the tally.

Usage: python scripts/explore/mgrast_select.py MGRAST_DB OUT_CSV
"""
import collections
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from marine_audit import KEPT, classify_sample, text_category  # noqa: E402

LOCAL_SCALE = "env_" + "local_scale"
FIELDS = ("material", "env_medium", "feature", LOCAL_SCALE, "biome", "env_broad_scale", "sample_type")

mg_db, out_csv = sys.argv[1:3]
con = sqlite3.connect(f"file:{mg_db}?mode=ro&immutable=1", uri=True)  # no locking: plain mode=ro fails on the cluster
con.row_factory = sqlite3.Row
cats = collections.defaultdict(collections.Counter)
for r in con.execute("select * from mgrast_samples"):
    fields = {f: (r[f] or "") for f in FIELDS if f in r.keys()}
    fields["sample_text"] = f"{r['sample_name'] or ''} {r['sample_description'] or ''}"
    cats[r["mgrast_project_id"]][classify_sample(fields, order=FIELDS + ("sample_text",)) or "none"] += 1

tally, samples = collections.Counter(), collections.Counter()
rows = []
for s in con.execute("select * from paper_seeds"):
    keys = s.keys()

    def g(k: str) -> str:
        return s[k] if k in keys and s[k] else ""

    project = g("native_project_accession") or g("source_project_id") or g("source_study_id")
    c = cats.get(project, collections.Counter())
    title_cat, _ = text_category(f"{g('study_title')} {g('primary_paper_title')}")
    n = sum(c.values())
    if any(c[k] for k in KEPT):
        decision = "keep_samples"
    elif n == c["none"] and title_cat in KEPT:
        decision = "keep_title"
    else:
        decision = "leave_out"
    tally[decision] += 1
    samples[decision] += n
    rows.append([project, decision, n, c["marine"], c["freshwater"], c["none"],
                 n - c["marine"] - c["freshwater"] - c["none"], title_cat or "", g("bioproject_accession"),
                 g("primary_doi"), g("primary_pmid"), g("study_title")[:200]])

with open(out_csv, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["mgrast_project", "decision", "samples", "marine", "freshwater", "uncategorized", "non_marine",
                "title_category", "bioproject", "doi", "pmid", "title"])
    w.writerows(rows)
for k in ("keep_samples", "keep_title", "leave_out"):
    print(f"{k}: {tally[k]} projects, {samples[k]:,} samples")
print("wrote", out_csv)
