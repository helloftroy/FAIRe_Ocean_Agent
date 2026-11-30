#!/usr/bin/env python3
"""One row per study from the strict-FAIRe copy, for the exploratory
figures in explore.md (2026-11-30). Read-only.

Columns: study_id, n_samples, n_runs, year (median eventDate year of its
samples), access (study_access.csv), project-level methods (assay_type,
target_gene, platform, instrument, otu_seq_comp_appr, otu_db: values of all
its assay rows, " | "-joined, unique), the most common sample-level value of
env_broad_scale / env_medium / nucl_acid_ext_kit / size_frac /
samp_collect_device / samp_store_sol, mean lat / lon, and completeness:
the share of KEY_TERMS that the study reports (sample terms: any sample
has a FAIRe-conforming or other: value; project terms: any assay row).

Usage: python scripts/explore/study_table.py STRICT_DIR OUT_CSV
"""
from __future__ import annotations

import collections
import csv
import statistics
import sys
from pathlib import Path

csv.field_size_limit(10**9)

PROJECT_JOINED = ("assay_type", "target_gene", "platform", "instrument", "otu_seq_comp_appr", "otu_db",
                  "lib_layout", "seq_kit")
SAMPLE_MODE = ("env_broad_scale", "env_medium", "nucl_acid_ext_kit", "size_frac", "samp_collect_device",
               "samp_store_sol", "samp_store_temp")
SAMPLE_KEY = ("decimalLatitude", "geo_loc_name", "eventDate", "minimumDepthInMeters", "env_broad_scale",
              "env_local_scale", "env_medium", "samp_collect_device", "samp_size", "size_frac",
              "filter_material", "samp_store_temp", "samp_store_sol", "samp_store_dur",
              "samp_vol_we_dna_ext", "nucl_acid_ext_kit", "nucl_acid_ext_lysis")
PROJECT_KEY = ("target_gene", "target_subfragment", "pcr_primer_forward", "pcr_primer_reverse", "ampliconSize",
               "annealingTemp", "pcr_cycles", "pcr_rep", "neg_cont_0_1", "pos_cont_0_1", "platform",
               "instrument", "seq_kit", "otu_seq_comp_appr", "otu_db")


def present(v: str) -> bool:
    v = (v or "").strip().lower()
    return bool(v) and not v.startswith(("missing", "not applicable", "not provided", "not collected"))


def main() -> None:
    strict, out = Path(sys.argv[1]), Path(sys.argv[2])
    access = {r["study_id"]: r["access"] for r in csv.DictReader(open(strict / "study_access.csv"))}

    proj: dict[str, dict[str, list[str]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        p = proj[r["internal_study_id"]]
        for k in set(PROJECT_JOINED) | set(PROJECT_KEY):
            for item in (r.get(k) or "").split(" | "):
                if present(item) and item not in p[k]:
                    p[k].append(item)

    n_s = collections.Counter()
    years = collections.defaultdict(list)
    lat, lon = collections.defaultdict(list), collections.defaultdict(list)
    modes = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    has = collections.defaultdict(set)
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        s = r["internal_study_id"].split("|")[0]
        n_s[s] += 1
        y = r["eventDate"][:4]
        if y.isdigit():
            years[s].append(int(y))
        try:
            lat[s].append(float(r["decimalLatitude"]))
            lon[s].append(float(r["decimalLongitude"]))
        except ValueError:
            pass
        for k in SAMPLE_MODE:
            if present(r[k]):
                modes[s][k][r[k].split(" | ")[0]] += 1
        for k in SAMPLE_KEY:
            if present(r[k]):
                has[s].add(k)
    n_r = collections.Counter(r["internal_study_id"].split("|")[0]
                              for r in csv.DictReader(open(strict / "experimentRunMetadata.csv", newline="")))

    rows = []
    for s, p in proj.items():
        row = {"study_id": s, "n_samples": n_s[s], "n_runs": n_r[s],
               "year": int(statistics.median(years[s])) if years[s] else "",
               "access": access.get(s, "")}
        row.update({k: " | ".join(p[k]) for k in PROJECT_JOINED})
        row.update({k: modes[s][k].most_common(1)[0][0] if modes[s][k] else "" for k in SAMPLE_MODE})
        row["lat"] = round(statistics.mean(lat[s]), 3) if lat[s] else ""
        row["lon"] = round(statistics.mean(lon[s]), 3) if lon[s] else ""
        if n_s[s]:
            row["sample_completeness"] = round(len(has[s]) / len(SAMPLE_KEY), 3)
        row["method_completeness"] = round(sum(bool(p[k]) for k in PROJECT_KEY) / len(PROJECT_KEY), 3)
        rows.append(row)
    cols = list(rows[0]) + (["sample_completeness"] if "sample_completeness" not in rows[0] else [])
    cols = [c for c in cols if c != "method_completeness"] + ["method_completeness"]
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as h:
        w = csv.DictWriter(h, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out}: {len(rows)} studies")


if __name__ == "__main__":
    main()
