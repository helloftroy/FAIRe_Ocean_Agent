#!/usr/bin/env python3
"""Studies and samples per discovery source (docs/pipeline_overview.md
section 1, 2026-12-01). Local; reads the cluster job's study_sources.csv
(cluster/run_source_counts.sbatch) and the strict export.

A study's source is the seed_source of its seed rows (several when the
same study was seeded twice); studies without a seed row are
"expansion" (discovery_trigger set: PubMed citation of a BioProject) or
"no seed row" (mostly studies merged into another). A sample counts once,
under the first of its studies that is in the export.

Writes OUT/source_table.csv (one row per source, "any" counts a study
under every source it has; "only" counts studies with that single source)
and prints it.

Usage: python scripts/explore/source_table.py STUDY_SOURCES_CSV STRICT_DIR OUT_DIR
"""
from __future__ import annotations

import collections
import csv
import sys
from pathlib import Path

csv.field_size_limit(10**9)
ORDER = ["mdp", "ena", "mgnify", "gold", "qiita", "cncb_gsa", "mgrast", "usual", "m3", "expansion", "no seed row"]


def main() -> None:
    sources_csv, strict, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    studies = {r["study_id"]: r for r in csv.DictReader(open(sources_csv, newline=""))}
    exported = {r["internal_study_id"] for r in csv.DictReader(open(strict / "projectMetadata.csv", newline=""))}
    samples = collections.Counter()
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        home = next((s for s in r["internal_study_id"].split("|") if s in exported), None)
        if home:
            samples[home] += 1

    def keys(r):
        if r["sources"]:
            return r["sources"].split("|")
        return ["expansion"] if r["discovery_trigger"] else ["no seed row"]

    t = collections.defaultdict(collections.Counter)
    for sid, r in studies.items():
        ks = keys(r)
        for k in ks:
            c = t[k]
            c["studies_any"] += 1
            c["studies_only"] += len(ks) == 1
            c["merged"] += r["canonical_status"] == "merged"
            c["not_relevant"] += r["marine_relevance_status"] == "not_relevant"
            if sid in exported:
                c["export_any"] += 1
                if len(ks) == 1:
                    c["export_only"] += 1
                    c["export_samples_only"] += samples[sid]
    multi = [sid for sid, r in studies.items() if len(keys(r)) > 1]
    t["(several sources)"]["studies_any"] = len(multi)
    t["(several sources)"]["export_only"] = sum(s in exported for s in multi)
    t["(several sources)"]["export_samples_only"] = sum(samples[s] for s in multi if s in exported)

    cols = ["studies_any", "studies_only", "merged", "not_relevant", "export_any", "export_only", "export_samples_only"]
    rows = [k for k in ORDER if k in t] + sorted(k for k in t if k not in ORDER)
    with open(out / "source_table.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["source"] + cols)
        for k in rows:
            w.writerow([k] + [t[k][c] for c in cols])
            print(k.ljust(18), " ".join(f"{t[k][c]:>8,}" for c in cols))
    print("totals: studies", len(studies), "exported", len(exported), "samples", sum(samples.values()))


if __name__ == "__main__":
    main()
