#!/usr/bin/env python3
"""Do the samples filed under each exported study belong to that study's
own BioProjects? (2026-12-12; explore.md A2j). Read-only on the export;
public ENA portal queries only.

1. For every BioProject (PRJNA / PRJEB / PRJDB) in projectMetadata
   project_id, ask ENA for its samples (result=sample and result=read_run,
   study_accession=...). Cached per project in CACHE_DIR/<PRJ>.json, so a
   rerun resumes.
2. A sample (INSDC BioSample: SAMN / SAMEA / SAMD) is "own" when one of
   the BioProjects of any study it is filed under lists it; otherwise
   "foreign". Studies with no BioProject, and non-INSDC samples (CNCB
   SAMC, GOLD-only), are "unchecked".
3. For foreign samples, ask ENA which project they really belong to
   (read_run, then sample, by sample_accession, 100 per query), and
   whether that project is already in the export under another study.

Writes OUT_DIR/:
  sample_audit.csv   samp_name, home_study, studies, status, true_projects,
                     true_project_studies (export studies holding a true project)
  study_audit.csv    per study: samples, own, foreign, unchecked, foreign
                     share, BioProjects, title, source
Usage:
  python scripts/explore/sample_project_audit.py STRICT_DIR
      [--cache data/audits/sample_audit/ena_cache] [--out data/audits/sample_audit]
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENA = "https://www.ebi.ac.uk/ena/portal/api/search"
PRJ = re.compile(r"\bPRJ(?:NA|EB|DB)\d+\b")
INSDC_SAMPLE = re.compile(r"^SAM(?:N|EA|D)\d+$")
csv.field_size_limit(10**9)


def ena(params: dict, tries: int = 4) -> list[dict]:
    url = ENA + "?" + urllib.parse.urlencode({**params, "format": "json"})
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "faire-sample-audit"})
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read()
            return json.loads(body) if body.strip() else []
        except Exception as exc:  # noqa: BLE001
            if i == tries - 1:
                print(f"  ENA failed: {exc} :: {url[:160]}", file=sys.stderr)
                raise
            time.sleep(3 * (i + 1))
    return []


def project_samples(prj: str, cache: Path) -> set[str]:
    """Samples with runs in the project (ENA filereport, read_run). The
    search endpoint took ~11 s per query; filereport usually < 1 s.
    Samples without runs are not listed here; a study sample missing from
    this list is looked up by its own accession afterwards, and counts as
    own when that lookup names one of the study's projects."""
    f = cache / f"{prj}.json"
    if f.exists():
        return set(json.loads(f.read_text()))
    url = "https://www.ebi.ac.uk/ena/portal/api/filereport?" + urllib.parse.urlencode(
        {"accession": prj, "result": "read_run", "fields": "sample_accession", "format": "tsv"})
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "faire-sample-audit"})
            with urllib.request.urlopen(req, timeout=180) as r:
                text = r.read().decode()
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (204, 400, 404):  # no runs / not an ENA project
                text = ""
                break
            if i == 3:
                raise
            time.sleep(3 * (i + 1))
        except Exception:  # noqa: BLE001
            if i == 3:
                raise
            time.sleep(3 * (i + 1))
    out = {line.split("\t")[-1] for line in text.splitlines()[1:] if line.strip()}
    out.discard("")
    f.write_text(json.dumps(sorted(out)))
    return out


def _lookup_chunk(chunk: list[str]) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    q = " OR ".join(f'sample_accession="{s}"' for s in chunk)
    for row in ena({"result": "read_run", "query": q, "fields": "sample_accession,study_accession", "limit": 0}):
        found.setdefault(row["sample_accession"], set()).add(row["study_accession"])
    missing = [s for s in chunk if s not in found]
    if missing:
        q = " OR ".join(f'sample_accession="{s}"' for s in missing)
        for row in ena({"result": "sample", "query": q, "fields": "sample_accession,study_accession", "limit": 0}):
            for p in (row.get("study_accession") or "").split(";"):
                if p:
                    found.setdefault(row["sample_accession"], set()).add(p)
    for s in chunk:
        found.setdefault(s, set())
    return found


def true_projects(samples: list[str], cache: Path) -> dict[str, set[str]]:
    """Real project(s) of each sample, by its own accession; 100 per query,
    6 queries at a time; cached in _foreign_lookup.json (resumes)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    f = cache / "_foreign_lookup.json"
    known = {k: set(v) for k, v in json.loads(f.read_text()).items()} if f.exists() else {}
    todo = [s for s in samples if s not in known]
    chunks = [todo[i:i + 100] for i in range(0, len(todo), 100)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_lookup_chunk, c) for c in chunks]
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                known.update(fut.result())
            except Exception:  # noqa: BLE001 -- leave those samples unknown
                pass
            if i % 50 == 0:
                f.write_text(json.dumps({k: sorted(v) for k, v in known.items()}))
                print(f"  sample lookups {i:,} / {len(chunks):,} batches", flush=True)
    f.write_text(json.dumps({k: sorted(v) for k, v in known.items()}))
    return known


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("strict")
    ap.add_argument("--cache", default=str(ROOT / "data/audits/sample_audit/ena_cache"))
    ap.add_argument("--out", default=str(ROOT / "data/audits/sample_audit"))
    a = ap.parse_args()
    strict, cache, out = Path(a.strict), Path(a.cache), Path(a.out)
    cache.mkdir(parents=True, exist_ok=True)

    study_prj = collections.defaultdict(set)
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        for s in r["internal_study_id"].split("|"):
            study_prj[s].update(PRJ.findall(r.get("project_id") or ""))
    exported = set(study_prj)
    prj_studies = collections.defaultdict(set)
    for s, ps in study_prj.items():
        for p in ps:
            prj_studies[p].add(s)

    all_prj = sorted(prj_studies)
    print(f"{len(all_prj):,} BioProjects to fetch from ENA (cached ones are skipped)", flush=True)
    prj_samples = {}
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def one(p):
        try:
            return p, project_samples(p, cache)
        except Exception:  # noqa: BLE001
            return p, None  # unknown: its samples count as unchecked

    with ThreadPoolExecutor(max_workers=8) as pool:
        for i, fut in enumerate(as_completed([pool.submit(one, p) for p in all_prj]), 1):
            p, v = fut.result()
            prj_samples[p] = v
            if i % 200 == 0:
                print(f"  projects {i:,} / {len(all_prj):,}", flush=True)

    rows = []
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        ids = [x for x in r["internal_study_id"].split("|") if x in exported]
        if not ids:
            continue
        name = r["samp_name"]
        prjs = set().union(*(study_prj[x] for x in ids))
        if not INSDC_SAMPLE.match(name) or not prjs or any(prj_samples.get(p) is None for p in prjs):
            status = "unchecked"
        elif any(name in prj_samples[p] for p in prjs):
            status = "own"
        else:
            status = "foreign"
        rows.append({"samp_name": name, "home_study": ids[0], "studies": "|".join(ids), "status": status})

    foreign = sorted({r["samp_name"] for r in rows if r["status"] == "foreign"})
    print(f"{len(rows):,} samples; foreign {len(foreign):,}; looking up their real projects", flush=True)
    real = true_projects(foreign, cache)
    for r in rows:
        if r["status"] == "foreign":
            tp = sorted(real.get(r["samp_name"], set()))
            own_prjs = set().union(*(study_prj[x] for x in r["studies"].split("|")))
            if set(tp) & own_prjs:
                r["status"] = "own"  # a sample without runs, listed under the project
            elif not tp:
                r["status"] = "unchecked"  # ENA has no project for it
            r["true_projects"] = " ".join(tp)
            r["true_project_studies"] = " ".join(sorted(set().union(*(prj_studies.get(p, set()) for p in tp)) if tp else set()))
        else:
            r["true_projects"] = r["true_project_studies"] = ""

    out.mkdir(parents=True, exist_ok=True)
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
    with (out / "study_audit.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "samples", "own", "foreign", "unchecked", "foreign_share", "bioprojects", "sources", "title"])
        for s, c in sorted(per.items(), key=lambda kv: -kv[1]["foreign"]):
            n = sum(c.values())
            checked = c["own"] + c["foreign"]
            w.writerow([s, n, c["own"], c["foreign"], c["unchecked"],
                        f"{c['foreign'] / checked:.3f}" if checked else "", " ".join(sorted(study_prj[s])),
                        src.get(s, ""), titles.get(s, "")])
    tot = collections.Counter(r["status"] for r in rows)
    print(json.dumps(tot))
    print(f"studies with any foreign sample: {sum(1 for c in per.values() if c['foreign']):,}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
