#!/usr/bin/env python3
"""Spot check of the strict-FAIRe copy with FAIRe-fier, the official FAIRe
validator (CSIRO, https://github.com/csiro/FAIRe-fier). Read-only on the
export. 2026-11-30.

For N randomly chosen studies (fixed seed), writes one workbook per study
in FAIRe template layout:
  projectMetadata: requirement_level_code, section, term_name, project_level
  sampleMetadata:  two comment rows (# requirement_level_code, # section),
                   then the header row, one row per sample
(internal_* columns dropped), runs fairefier_cli.py on it against our pinned
checklist v1.0.2, and summarises the issues over all studies.

FAIRe-fier checks projectMetadata and sampleMetadata only (not
experimentRunMetadata).

Usage: python scripts/faire_strict/fairefier_spotcheck.py STRICT_DIR OUT_DIR
           FAIREFIER_DIR [N=30]
  FAIREFIER_DIR holds fairefier_cli.py and a .venv with its requirements.
Writes OUT_DIR/<study>/ (workbook + validator outputs), OUT_DIR/summary.csv
(one row per study) and OUT_DIR/issues_by_term.csv.
"""
from __future__ import annotations

import collections
import csv
import json
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

csv.field_size_limit(10**9)
CHECKLIST = Path(__file__).resolve().parents[2] / "reference/faire/FAIRe_checklist/FAIRe_checklist_v1.0.2.xlsx"
SEED = 20261130


NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def as_cell(v: str):
    """Numbers as Excel numbers, as a submitter's workbook would hold them:
    FAIRe-fier's text parser rejects any number stored as text that has a
    '.' or a '-' (e.g. "37.52", "-2")."""
    return float(v) if NUMBER.match(v) else v


def main() -> None:
    strict, out, tool = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 30
    out.mkdir(parents=True, exist_ok=True)
    checklist_dir = out / "_checklist"
    checklist_dir.mkdir(exist_ok=True)
    shutil.copy(CHECKLIST, checklist_dir / CHECKLIST.name)
    cl = pd.read_excel(CHECKLIST, sheet_name="checklist")
    info = {r.term_name: (r.requirement_level_code, r.section) for r in cl.itertuples()}

    with open(strict / "projectMetadata.csv", newline="") as h:
        projects = {r["internal_study_id"]: r for r in csv.DictReader(h)}
    # only studies that have sample rows
    samples: dict[str, list[dict]] = collections.defaultdict(list)
    with open(strict / "sampleMetadata.csv", newline="") as h:
        reader = csv.DictReader(h)
        sample_cols = [c for c in reader.fieldnames if not c.startswith("internal_")]
        ids_with_samples = set()
        rows_by_home = collections.defaultdict(list)
        for r in reader:
            home = r["internal_study_id"].split("|")[0]
            ids_with_samples.add(home)
            rows_by_home[home].append(r)
    pool = sorted(s for s in projects if s in ids_with_samples)
    chosen = random.Random(SEED).sample(pool, min(n, len(pool)))
    for s in chosen:
        samples[s] = rows_by_home[s]
    del rows_by_home

    summary, issues = [], collections.Counter()
    issue_studies = collections.defaultdict(set)
    for s in chosen:
        d = out / s
        d.mkdir(exist_ok=True)
        p = projects[s]
        pm = pd.DataFrame(
            [(info.get(t, ("", ""))[0], info.get(t, ("", ""))[1], t, v)
             for t, v in p.items() if not t.startswith("internal_")],
            columns=["requirement_level_code", "section", "term_name", "project_level"])
        sm = pd.DataFrame([{c: as_cell(r[c]) for c in sample_cols} for r in samples[s]], columns=sample_cols)
        head = pd.DataFrame([
            ["# requirement_level_code", *[info.get(c, ("", ""))[0] for c in sample_cols[1:]]],
            ["# section", *[info.get(c, ("", ""))[1] for c in sample_cols[1:]]],
            sample_cols,
        ], columns=sample_cols)
        wb = d / f"{s}.xlsx"
        with pd.ExcelWriter(wb) as w:
            pm.to_excel(w, sheet_name="projectMetadata", index=False)
            pd.concat([head, sm]).to_excel(w, sheet_name="sampleMetadata", index=False, header=False)
        proc = subprocess.run(
            [str(tool / ".venv/bin/python"), str(tool / "fairefier_cli.py"), str(wb), "-o", str(d),
             "--checklist_dir", str(checklist_dir), "--checklist_version", "v1.0.2"],
            capture_output=True, text=True)
        (d / "cli.log").write_text(proc.stdout + proc.stderr)
        js = d / "fairefier_summary.json"
        res = json.loads(js.read_text()) if js.exists() else {}
        row = {"study_id": s, "samples": len(sm), "exit": proc.returncode}
        for k, v in res.items():
            if not isinstance(v, (dict, list)):
                row[k] = v
            elif isinstance(v, dict):
                for k2, v2 in v.items():
                    if not isinstance(v2, (dict, list)):
                        row[f"{k}.{k2}"] = v2
        summary.append(row)
        tsv = d / "fairefier_issues.tsv"
        if tsv.exists():
            for r in csv.DictReader(open(tsv), delimiter="\t"):
                key = (r["worksheet"], r["level"], r["term"], r["message"][:120])
                issues[key] += 1
                issue_studies[key].add(s)
        print(s, len(sm), "samples", "exit", proc.returncode, flush=True)

    cols = sorted({k for r in summary for k in r}, key=lambda c: (c not in ("study_id", "samples", "exit"), c))
    with open(out / "summary.csv", "w", newline="") as h:
        w = csv.DictWriter(h, fieldnames=cols)
        w.writeheader()
        w.writerows(summary)
    with open(out / "issues_by_term.csv", "w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["worksheet", "level", "term", "message", "records", "studies"])
        for (ws, lv, t, m), c in sorted(issues.items(), key=lambda x: -len(issue_studies[x[0]])):
            w.writerow([ws, lv, t, m, c, len(issue_studies[(ws, lv, t, m)])])
    print(f"wrote {out}/summary.csv and issues_by_term.csv")


if __name__ == "__main__":
    main()
