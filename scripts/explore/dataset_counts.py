#!/usr/bin/env python3
"""Headline counts of a strict FAIRe export, split by paper access
(2026-12-04). Local; no database.

Columns: all exported studies, then by the study's paper access
(study_access.csv): full text read / paywalled (a paper, but no PDF or
PMC text) / no paper (repository records only). A shared sample or
library counts once, under the first of its studies in the export (its
home study); "studies with samples" counts every study that lists a
sample. Amplicon = at least one ENA run with library_strategy AMPLICON
(LIBRARY_STRATEGY_CSV, optional).

Writes OUT_CSV and prints a markdown table.

Usage: python scripts/explore/dataset_counts.py STRICT_DIR OUT_CSV [LIBRARY_STRATEGY_CSV]
"""
from __future__ import annotations

import collections
import csv
import re
import sys
from pathlib import Path

csv.field_size_limit(10**9)
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
YEAR = re.compile(r"^\d{4}")
GROUPS = [("fulltext", "Full text read"), ("no_fulltext", "Paywalled (no PDF)"), ("no_publication", "No paper (repository only)")]


def main() -> None:
    strict, out = Path(sys.argv[1]), Path(sys.argv[2])
    lib = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    access = {r["study_id"]: r["access"] for r in csv.DictReader(open(strict / "study_access.csv", newline=""))}
    amplicon = set()
    if lib:
        amplicon = {r["study_id"] for r in csv.DictReader(open(lib, newline=""))
                    if r["library_strategy"].upper() == "AMPLICON"}

    m = collections.defaultdict(collections.Counter)  # metric -> group -> n
    order: list[str] = []

    def add(metric: str, study: str | None, n: int = 1) -> None:
        if metric not in order:
            order.append(metric)
        g = access.get(study, "unknown") if study else "unknown"
        m[metric][g] += n
        m[metric]["all"] += n

    project = list(csv.DictReader(open(strict / "projectMetadata.csv", newline="")))
    studies = list(dict.fromkeys(r["internal_study_id"] for r in project))
    exported = set(studies)
    metab, bioprojects = set(), collections.defaultdict(set)
    for r in project:
        add("projectMetadata rows (study x assay)", r["internal_study_id"])
        if "metabarcoding" in r.get("assay_type", ""):
            metab.add(r["internal_study_id"])
        for acc in re.findall(r"PRJ[A-Z]{1,2}\d+", r.get("project_id", "")):
            bioprojects[access.get(r["internal_study_id"], "unknown")].add(acc)
            bioprojects["all"].add(acc)
    for s in studies:
        add("Studies", s)

    def table(name: str) -> tuple[set, collections.Counter, int, int]:
        listed, home, shared, n_rows = set(), collections.Counter(), 0, 0
        coords = dated = 0
        for r in csv.DictReader(open(strict / f"{name}.csv", newline="")):
            n_rows += 1
            ids = [s for s in r["internal_study_id"].split("|") if s in exported]
            listed.update(ids)
            if ids:
                home[ids[0]] += 1
            if len(ids) > 1:
                shared += 1
            if name == "sampleMetadata":
                # the strict copy writes "missing: ..." into empty cells
                coords += bool(NUMBER.match(r.get("decimalLatitude", "").strip()))
                dated += bool(YEAR.match(r.get("eventDate", "").strip()))
        return listed, home, shared, (coords, dated, n_rows)

    s_listed, s_home, s_shared, (coords, dated, _) = table("sampleMetadata")
    r_listed, r_home, r_shared, (_, _, n_runs) = table("experimentRunMetadata")
    for s in studies:
        if s in s_listed:
            add("Studies with samples", s)
        if s in r_listed:
            add("Studies with sequencing libraries", s)
        if s not in s_listed and s not in r_listed:
            add("Studies with neither samples nor libraries (paper only)", s)
        if s in metab:
            add("Studies the paper calls metabarcoding", s)
        if s in amplicon:
            add("Studies with ENA AMPLICON runs", s)
    for s, n in s_home.items():
        add("Samples (counted under home study)", s, n)
    for s, n in r_home.items():
        add("Sequencing libraries (counted under home study)", s, n)
    for g in ["all"] + [k for k, _ in GROUPS]:
        m["Distinct BioProject accessions (PRJ...)"][g] = len(bioprojects[g])
    order.append("Distinct BioProject accessions (PRJ...)")
    extra = [("Samples listed by more than one study", s_shared),
             ("Samples with coordinates", coords), ("Samples with a collection date", dated),
             ("Libraries listed by more than one study", r_shared),
             ("Libraries whose studies are all outside the export", n_runs - sum(r_home.values()))]

    cols = ["all"] + [k for k, _ in GROUPS]
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["metric", "All"] + [label for _, label in GROUPS])
        for k in order:
            w.writerow([k] + [m[k][c] for c in cols])
        for k, v in extra:
            w.writerow([k, v, "", "", ""])
    print("| Count | All | " + " | ".join(label for _, label in GROUPS) + " |")
    print("|---|---|---|---|---|")
    for k in order:
        print(f"| {k} | " + " | ".join(f"{m[k][c]:,}" for c in cols) + " |")
    for k, v in extra:
        print(f"| {k} | {v:,} | | | |")
    if any(m[k]["unknown"] for k in order):
        print("(some studies have no access row: counted under All only)")


if __name__ == "__main__":
    main()
