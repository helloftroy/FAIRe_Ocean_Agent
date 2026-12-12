#!/usr/bin/env python3
"""Do the samples filed under each exported study belong to that study's
own BioProjects? (2026-12-12; explore.md A2j). Read-only on the export;
public ENA portal queries only.

Each INSDC sample (SAMN / SAMEA / SAMD) gets its real project(s):
1. from the local ENA crawl (data/seed_discovery/mgnify_paper_seeds.sqlite,
   ena_runs: sample -> bioproject / study), no network;
2. otherwise from ENA, by its own accession: read_run (300 per POST query,
   4 at a time), then result=sample for samples without runs.
   (Fetching each project's sample list instead took 11-55 s per project.)
Results are cached in OUT/true_projects.json (resumes).

A sample is "own" when one of its real projects is a BioProject (or ENA
study) of a study it is filed under, "foreign" otherwise, "unchecked" when
ENA has no project for it or it is not an INSDC sample (CNCB SAMC ...).
For foreign samples, true_project_studies lists the exported studies that
hold one of its real projects (the place it should live).

Writes OUT/sample_audit.csv and OUT/study_audit.csv.
Usage:
  python scripts/explore/sample_project_audit.py STRICT_DIR [--out data/audits/sample_audit]
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENA = "https://www.ebi.ac.uk/ena/portal/api/search"
PRJ = re.compile(r"\b(?:PRJ(?:NA|EB|DB)\d+|[EDS]RP\d+)\b")
INSDC_SAMPLE = re.compile(r"^SAM(?:N|EA|D)\d+$")
csv.field_size_limit(10**9)


def ena_post(result: str, accs: list[str], fields: str) -> list[dict]:
    q = " OR ".join(f'sample_accession="{a}"' for a in accs)
    data = urllib.parse.urlencode({"result": result, "query": q, "fields": fields, "format": "json", "limit": 0}).encode()
    for i in range(5):
        try:
            req = urllib.request.Request(ENA, data=data, headers={
                "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "faire-sample-audit"})
            with urllib.request.urlopen(req, timeout=600) as r:
                body = r.read()
            return json.loads(body) if body.strip() else []
        except Exception as exc:  # noqa: BLE001
            if i == 4:
                print(f"  ENA {result} failed for {len(accs)} samples: {exc}", file=sys.stderr, flush=True)
                raise
            time.sleep(10 * (i + 1))
    return []


def lookup(chunk: list[str]) -> dict[str, list[str]]:
    found = collections.defaultdict(set)
    for row in ena_post("read_run", chunk, "sample_accession,study_accession,secondary_study_accession"):
        for k in ("study_accession", "secondary_study_accession"):
            if row.get(k):
                found[row["sample_accession"]].add(row[k])
    missing = [s for s in chunk if s not in found]
    for i in range(0, len(missing), 100):  # samples with no runs; the sample endpoint fails on big queries
        try:
            for row in ena_post("sample", missing[i:i + 100], "sample_accession,study_accession"):
                for p in (row.get("study_accession") or "").split(";"):
                    if p:
                        found[row["sample_accession"]].add(p)
        except Exception:  # noqa: BLE001 -- leave them unknown
            pass
    return {s: sorted(found.get(s, ())) for s in chunk}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("strict")
    ap.add_argument("--out", default=str(ROOT / "data/audits/sample_audit"))
    ap.add_argument("--seed-db", default=str(ROOT / "data/seed_discovery/mgnify_paper_seeds.sqlite"))
    a = ap.parse_args()
    strict, out = Path(a.strict), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cache_f = out / "true_projects.json"

    study_prj = collections.defaultdict(set)
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        for s in r["internal_study_id"].split("|"):
            study_prj[s].update(PRJ.findall(r.get("project_id") or ""))
    exported = set(study_prj)
    prj_studies = collections.defaultdict(set)
    for s, ps in study_prj.items():
        for p in ps:
            prj_studies[p].add(s)

    samples = []
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        ids = [x for x in r["internal_study_id"].split("|") if x in exported]
        if ids:
            samples.append((r["samp_name"], ids))
    insdc = sorted({n for n, _ in samples if INSDC_SAMPLE.match(n)})

    true = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    if not true:
        c = sqlite3.connect(f"file:{a.seed_db}?mode=ro", uri=True)
        local = collections.defaultdict(set)
        want = set(insdc)
        for sa, bp, st, sst in c.execute(
                "select sample_accession, bioproject_accession, study_accession, secondary_study_accession from ena_runs"):
            if sa in want:
                local[sa].update(x for x in (bp, st, sst) if x)
        true = {k: sorted(v) for k, v in local.items()}
        cache_f.write_text(json.dumps(true))
        print(f"local ENA crawl: {len(true):,} of {len(insdc):,} samples", flush=True)
    todo = [s for s in insdc if s not in true]
    chunks = [todo[i:i + 300] for i in range(0, len(todo), 300)]
    print(f"ENA lookups: {len(todo):,} samples in {len(chunks):,} queries", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(lookup, ch) for ch in chunks]
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                true.update(fut.result())
            except Exception:  # noqa: BLE001
                pass
            if i % 20 == 0 or i == len(chunks):
                cache_f.write_text(json.dumps(true))
                print(f"  {i:,} / {len(chunks):,} queries", flush=True)

    rows = []
    for name, ids in samples:
        prjs = set().union(*(study_prj[x] for x in ids))
        tp = set(true.get(name, []))
        if not INSDC_SAMPLE.match(name) or not tp:
            status = "unchecked"
        elif tp & prjs:
            status = "own"
        else:
            status = "foreign"
        where = sorted(set().union(*(prj_studies.get(p, set()) for p in tp)) - set(ids)) if status == "foreign" else []
        rows.append({"samp_name": name, "home_study": ids[0], "studies": "|".join(ids), "status": status,
                     "true_projects": " ".join(sorted(tp)), "true_project_studies": " ".join(where)})
    with (out / "sample_audit.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    titles = {}
    tf = ROOT / "data/audits/study_titles.csv"
    if tf.exists():
        titles = {r["study_id"]: r["title"] for r in csv.DictReader(open(tf, newline=""))}
    src = {}
    sf = ROOT / "data/audits/source_counts/study_sources.csv"
    if sf.exists():
        src = {r["study_id"]: r["sources"] for r in csv.DictReader(open(sf, newline=""))}
    per = collections.defaultdict(collections.Counter)
    for r in rows:
        per[r["home_study"]][r["status"]] += 1
        if r["status"] == "foreign" and r["true_project_studies"]:
            per[r["home_study"]]["foreign_has_home"] += 1
    with (out / "study_audit.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "samples", "own", "foreign", "foreign_has_home", "unchecked", "foreign_share",
                    "bioprojects", "sources", "title"])
        for s, c in sorted(per.items(), key=lambda kv: -kv[1]["foreign"]):
            n = c["own"] + c["foreign"] + c["unchecked"]
            checked = c["own"] + c["foreign"]
            w.writerow([s, n, c["own"], c["foreign"], c["foreign_has_home"], c["unchecked"],
                        f"{c['foreign'] / checked:.3f}" if checked else "", " ".join(sorted(study_prj[s])),
                        src.get(s, ""), titles.get(s, "")])
    tot = collections.Counter(r["status"] for r in rows)
    print(json.dumps(tot))
    print(f"studies with any foreign sample: {sum(1 for c in per.values() if c['foreign']):,}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
