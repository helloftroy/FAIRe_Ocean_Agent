#!/usr/bin/env python3
"""ENA study titles for every project accession in a strict export
(2026-12-19, explore.md A2s). Public ENA portal search, 100 accessions per
POST. Writes OUT/titles.csv (study_id, project_id, samples, title); resumes
from it.

Usage: python scripts/explore/export_titles.py STRICT_DIR OUT_DIR
"""
from __future__ import annotations

import csv
import collections
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

csv.field_size_limit(sys.maxsize)
ACC_PREFIXES = ("PRJ", "ERP", "SRP", "DRP")


def fetch(accs: list[str]) -> dict[str, str]:
    q = " OR ".join(f"study_accession={a} OR secondary_study_accession={a}" for a in accs)
    data = urllib.parse.urlencode({"result": "study", "query": q, "format": "json",
                                   "fields": "study_accession,secondary_study_accession,study_title"}).encode()
    for attempt in range(5):
        try:
            with urllib.request.urlopen("https://www.ebi.ac.uk/ena/portal/api/search", data, timeout=180) as r:
                rows = json.load(r)
            out = {}
            for row in rows:
                for k in ("study_accession", "secondary_study_accession"):
                    if row.get(k):
                        out[row[k]] = row.get("study_title", "")
            return out
        except Exception as e:  # noqa: BLE001
            print("retry", attempt, e, flush=True)
            time.sleep(10 * (attempt + 1))
    return {}


def main() -> None:
    strict, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    projects = {r["internal_study_id"]: r["project_id"] for r in csv.DictReader((strict / "projectMetadata.csv").open())}
    n = collections.Counter()
    for r in csv.DictReader((strict / "sampleMetadata.csv").open()):
        for s in r["internal_study_id"].split("|"):
            n[s] += 1
    cache_file = out / "title_cache.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    accs = sorted({a.strip() for p in projects.values() for a in p.split("|")
                   if a.strip().startswith(ACC_PREFIXES)} - set(cache))
    for i in range(0, len(accs), 100):
        chunk = accs[i:i + 100]
        got = fetch(chunk)
        for a in chunk:
            cache[a] = got.get(a, "")
        cache_file.write_text(json.dumps(cache))
        print(f"{i + len(chunk)} / {len(accs)}", flush=True)
    with (out / "titles.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["study_id", "project_id", "samples", "title"])
        for s in sorted(projects, key=lambda s: -n[s]):
            title = " / ".join(t for t in (cache.get(a.strip(), "") for a in projects[s].split("|")) if t)
            w.writerow([s, projects[s], n[s], title])


if __name__ == "__main__":
    main()
