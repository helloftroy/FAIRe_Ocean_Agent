#!/usr/bin/env python3
"""Population and order for the LLM + regex rerun (2026-11-30, explore.md
A2e): every study in the strict export whose paper full text we have.

priority 1: amplicon study with deposited samples (ENA library_strategy
            AMPLICON, or paper assay_type metabarcoding)
priority 2: other studies with deposited samples or libraries
priority 3: studies with no deposited data linked

Usage: python scripts/llm_rerun/make_study_list.py STRICT_DIR LIBRARY_STRATEGY_CSV STUDY_TABLE_CSV OUT_CSV
"""
from __future__ import annotations

import csv
import sys

csv.field_size_limit(10**9)
strict, lib_csv, table_csv, out = sys.argv[1:5]
access = {r["study_id"]: r["access"] for r in csv.DictReader(open(f"{strict}/study_access.csv"))}
amplicon = {r["study_id"] for r in csv.DictReader(open(lib_csv)) if r["library_strategy"].upper() == "AMPLICON"}
table = {r["study_id"]: r for r in csv.DictReader(open(table_csv))}
studies, metab = [], set()
for r in csv.DictReader(open(f"{strict}/projectMetadata.csv", newline="")):
    s = r["internal_study_id"]
    if "metabarcoding" in r["assay_type"]:
        metab.add(s)
    if s not in studies:
        studies.append(s)
rows = []
for s in studies:
    if access.get(s) != "fulltext":
        continue
    t = table.get(s, {})
    has_data = int(t.get("n_samples") or 0) > 0 or int(t.get("n_runs") or 0) > 0
    if has_data and (s in amplicon or s in metab):
        priority, reason = 1, "amplicon with data"
    elif has_data:
        priority, reason = 2, "other with data"
    else:
        priority, reason = 3, "no deposited data"
    rows.append((priority, s, reason))
rows.sort()
with open(out, "w", newline="") as h:
    w = csv.writer(h)
    w.writerow(["study_id", "priority", "reason"])
    w.writerows([(s, p, r) for p, s, r in rows])
from collections import Counter
print(len(rows), "studies", Counter(p for p, _, _ in rows))
