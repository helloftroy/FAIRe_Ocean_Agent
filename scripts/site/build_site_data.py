#!/usr/bin/env python3
"""Data files for the website draft (site/), from a strict FAIRe export
(2026-12-04). Local, read-only on its inputs.

Writes OUT_DIR/:
  summary.json   headline counts and the export name
  studies.json   one record per exported study, one JSON object per line
                 inside a single array (label, links, assays, genes,
                 counts, years, place, paper access, source, completeness)
  grid.json      cell size; each study record carries its samples per
                 1 degree cell ("cells": flat [cell index, count, ...],
                 index = lat row * 360 + lon column, from 90S / 180W)
  fill.json      per FAIRe term: table, section, requirement, % filled
                 (fill_summary.csv: value or "other" counts as filled)
  sources.json   studies per discovery source and what happened to them
  land.json      Natural Earth 1:110m land rings, coordinates rounded
  faire/         the three strict FAIRe tables split by study for the
                 download buttons: <table>_<k>.csv.gz.b64.txt (gzip,
                 base64-encoded because artifacts do not serve .gz) holds the rows of
                 the studies whose record says "k" (k = 0..SHARDS-1, by
                 sample count so the pieces are even), no header row;
                 headers.json has each table's header. Each row goes once
                 into the piece of its home study (first exported study
                 listed); a row shared with studies in other pieces is
                 copied into <table>_x<k>.csv.gz for those. Gzip members
                 concatenate, so header + all main pieces = the full table
                 (the full-dataset download does that); a selection reads
                 main + x pieces of its studies.

A shared sample or library counts once, under the first of its studies in
the export (its home study), as dataset_counts.py does. Completeness of a
study = share of the mandatory and highly recommended project fields
that hold a value, over its project rows; sample completeness = the same
over its home samples' mandatory and highly recommended sample fields.

Usage:
  python scripts/site/build_site_data.py STRICT_DIR OUT_DIR
      [--sources data/audits/source_counts/study_sources.csv]
      [--titles STUDY_TITLES_CSV]   (scripts/site/study_titles.py, cluster)
      [--programs data/audits/study_programs.csv]  (scripts/site/study_programs.py)

Each study record also carries "programs" (sampling program / expedition
labels) and "cruise" (up to three short cruise texts as reported), from
--programs when that file exists (2026-12-12).
"""
from __future__ import annotations

import argparse
import collections
import base64
import csv
import gzip
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "faire_strict"))
from fill_summary import classify  # noqa: E402

csv.field_size_limit(10**9)
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
YEAR = re.compile(r"^(\d{4})")
DOI = re.compile(r"\b10\.\d{4,9}/\S+", re.I)
PRJ = re.compile(r"\bPRJ[A-Z]{1,2}\d+\b")
GROUPS = {"mdp": "Seed DOI lists", "usual": "Seed DOI lists", "m3": "Seed DOI lists", "ena": "ENA",
          "mgnify": "MGnify", "gold": "JGI GOLD", "qiita": "Qiita", "cncb_gsa": "CNCB GSA", "mgrast": "MG-RAST"}
SOURCE_ORDER = ["Seed DOI lists", "ENA", "MGnify", "JGI GOLD", "Qiita", "CNCB GSA", "MG-RAST",
                "Citing papers", "Several sources", "No seed row"]
CELL = 1.0
SHARDS = 32


def filled(v: str | None) -> bool:
    return classify(v or "") in ("value", "other")


def clean(v: str | None) -> str:
    v = (v or "").strip()
    return "" if not filled(v) else v


def source_group(r: dict) -> str:
    if r["sources"]:
        ks = {GROUPS.get(k, k) for k in r["sources"].split("|")}
        return "Several sources" if len(ks) > 1 else ks.pop()
    return "Citing papers" if r.get("discovery_trigger") else "No seed row"


def dump_lines(path: Path, records: list[dict]) -> None:
    with path.open("w") as fh:
        fh.write("[\n")
        fh.write(",\n".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False) for r in records))
        fh.write("\n]\n")


def write_shards(strict: Path, out: Path, shard_of: dict[str, int]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    headers = {}
    for table in ("projectMetadata", "sampleMetadata", "experimentRunMetadata"):
        names = [f"{table}_{k}" for k in range(SHARDS)] + [f"{table}_x{k}" for k in range(SHARDS)]
        bufs = [io.BytesIO() for _ in names]
        gzs = [gzip.GzipFile(fileobj=b, mode="wb", compresslevel=9, mtime=0) for b in bufs]
        handles = [io.TextIOWrapper(g, encoding="utf-8", newline="") for g in gzs]
        writers = [csv.writer(h, lineterminator="\n") for h in handles]
        with open(strict / f"{table}.csv", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader)
            headers[table] = header
            col = header.index("internal_study_id")
            for row in reader:
                ks = [shard_of[x] for x in row[col].split("|") if x in shard_of]
                if not ks:
                    continue
                writers[ks[0]].writerow(row)
                for k in set(ks) - {ks[0]}:
                    writers[SHARDS + k].writerow(row)
        for name, h, g, b in zip(names, handles, gzs, bufs):
            h.flush()
            h.detach()
            g.close()
            # artifacts do not serve .gz, so the gzip bytes travel as base64 text
            (out / f"{name}.csv.gz.b64.txt").write_bytes(base64.b64encode(b.getvalue()))
    (out / "headers.json").write_text(json.dumps(headers))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("strict")
    ap.add_argument("out")
    ap.add_argument("--sources", default=str(ROOT / "data/audits/source_counts/study_sources.csv"))
    ap.add_argument("--titles")
    ap.add_argument("--programs", default=str(ROOT / "data/audits/study_programs.csv"))
    a = ap.parse_args()
    strict, out = Path(a.strict), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    fill_rows = list(csv.DictReader(open(strict / "fill_summary.csv", newline="")))
    req = collections.defaultdict(dict)
    for r in fill_rows:
        req[r["table"]][r["term"]] = r["requirement"]
    key_terms = {t: [k for k, v in d.items() if v in ("M", "HR")] for t, d in req.items()}

    access = {r["study_id"]: r["access"] for r in csv.DictReader(open(strict / "study_access.csv", newline=""))}
    srcrows = {r["study_id"]: r for r in csv.DictReader(open(a.sources, newline=""))} if Path(a.sources).exists() else {}
    programs = {}
    if Path(a.programs).exists():
        programs = {r["study_id"]: r for r in csv.DictReader(open(a.programs, newline=""))}
    titles = {}
    if a.titles:
        titles = {r["study_id"]: r for r in csv.DictReader(open(a.titles, newline=""))}

    # project rows
    st: dict[str, dict] = {}
    proj_fill = collections.defaultdict(lambda: [0, 0])
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        s = r["internal_study_id"]
        d = st.setdefault(s, {"id": s, "assays": set(), "genes": set(), "primers": set(), "platforms": set(),
                              "project_ids": set(), "citation": "", "summary": ""})
        for part in (r.get("assay_type") or "").split("|"):
            part = clean(part).replace("other: ", "")
            if part:
                d["assays"].add(part.strip())
        for col, key in (("target_gene", "genes"), ("instrument", "platforms")):
            for part in clean(r.get(col)).split("|"):
                part = re.sub(r"\s*\[[A-Za-z]+_?:?\d+\]", "", part.replace("other: ", "")).strip()
                if part and not part.startswith("("):
                    d[key].add(part[:60])
        f, rv = clean(r.get("pcr_primer_name_forward")), clean(r.get("pcr_primer_name_reverse"))
        if f or rv:
            d["primers"].add(f"{f or '?'} / {rv or '?'}"[:60])
        d["project_ids"].add(clean(r.get("project_id")))
        if not d["summary"]:
            d["summary"] = clean(r.get("study_factor"))[:600]
        if not d["citation"]:
            d["citation"] = clean(r.get("bibliographicCitation"))[:300]
        pf = proj_fill[s]
        for t in key_terms["projectMetadata"]:
            pf[0] += filled(r.get(t))
            pf[1] += 1
    exported = set(st)

    # samples
    n_samp = collections.Counter()
    samp_fill = collections.defaultdict(lambda: [0, 0])
    geo = collections.defaultdict(lambda: [999.0, -999.0, 999.0, -999.0, 0.0, 0.0, 0])
    years = collections.defaultdict(lambda: [9999, 0])
    media = collections.defaultdict(collections.Counter)
    grid = collections.defaultdict(collections.Counter)
    tot_samples = with_coords = with_date = shared_samples = 0
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        ids = [x for x in r["internal_study_id"].split("|") if x in exported]
        if not ids:
            continue
        tot_samples += 1
        shared_samples += len(ids) > 1
        s = ids[0]
        n_samp[s] += 1
        sf = samp_fill[s]
        for t in key_terms["sampleMetadata"]:
            sf[0] += filled(r.get(t))
            sf[1] += 1
        lat, lon = (r.get("decimalLatitude") or "").strip(), (r.get("decimalLongitude") or "").strip()
        if NUMBER.match(lat) and NUMBER.match(lon):
            la, lo = float(lat), float(lon)
            if -90 <= la <= 90 and -180 <= lo <= 180:
                with_coords += 1
                g = geo[s]
                g[0], g[1], g[2], g[3] = min(g[0], la), max(g[1], la), min(g[2], lo), max(g[3], lo)
                g[4] += la
                g[5] += lo
                g[6] += 1
                i, j = min(int((la + 90) // CELL), int(180 / CELL) - 1), min(int((lo + 180) // CELL), int(360 / CELL) - 1)
                grid[s][i * int(360 / CELL) + j] += 1
        m = YEAR.match((r.get("eventDate") or "").strip())
        if m and 1900 < int(m.group(1)) < 2030:
            with_date += 1
            y = years[s]
            y[0], y[1] = min(y[0], int(m.group(1))), max(y[1], int(m.group(1)))
        med = clean(r.get("env_medium"))
        if med:
            media[s][re.sub(r"\s*\[ENVO:\d+\]", "", med.replace("other: ", ""))[:50]] += 1

    # libraries
    n_lib = collections.Counter()
    tot_libs = 0
    for r in csv.DictReader(open(strict / "experimentRunMetadata.csv", newline="")):
        ids = [x for x in r["internal_study_id"].split("|") if x in exported]
        if ids:
            tot_libs += 1
            n_lib[ids[0]] += 1

    records = []
    bioprojects = set()
    for s, d in st.items():
        ids = " ".join(d["project_ids"])
        doi = (DOI.search(ids) or DOI.search(d["citation"]))
        doi = doi.group(0).rstrip(".,;)") if doi else ""
        prj = sorted(set(PRJ.findall(ids)))
        bioprojects.update(prj)
        t = titles.get(s, {})
        g = geo.get(s)
        pf, sf = proj_fill[s], samp_fill.get(s)
        src = srcrows.get(s)
        rec = {
            "id": s,
            "title": (t.get("title") or "").replace("\ufffd", " ").strip()[:300],  # one source title has a broken character
            "year": (t.get("year") or "").strip(),
            "doi": doi,
            "bioprojects": prj[:20],
            "assays": sorted(d["assays"]),
            "genes": sorted(d["genes"])[:6],
            "primers": sorted(d["primers"])[:6],
            "platforms": sorted(d["platforms"])[:4],
            "samples": n_samp.get(s, 0),
            "libraries": n_lib.get(s, 0),
            "years": [years[s][0], years[s][1]] if s in years else None,
            "bbox": [round(g[0], 2), round(g[1], 2), round(g[2], 2), round(g[3], 2)] if g else None,
            "center": [round(g[4] / g[6], 2), round(g[5] / g[6], 2)] if g else None,
            "medium": media[s].most_common(1)[0][0] if media.get(s) else "",
            "summary": d["summary"],
            "access": access.get(s, "unknown"),
            "source": source_group(src) if src else "No seed row",
            "programs": [x for x in programs.get(s, {}).get("programs", "").split(" | ") if x],
            "cruise": [x for x in programs.get(s, {}).get("cruise_text", "").split(" | ") if x],
            "project_fill": round(pf[0] / pf[1], 3) if pf[1] else 0,
            "sample_fill": round(sf[0] / sf[1], 3) if sf and sf[1] else None,
            "cells": [x for k, n in sorted(grid[s].items()) for x in (k, n)] if s in grid else [],
        }
        records.append(rec)
    records.sort(key=lambda r: (-r["samples"], r["id"]))
    shard_of = {}
    for i, rec in enumerate(records):
        rec["k"] = shard_of[rec["id"]] = i % SHARDS
    write_shards(strict, out / "faire", shard_of)
    dump_lines(out / "studies.json", records)

    acc = collections.Counter(r["access"] for r in records)
    summary = {
        "export": strict.name,
        "studies": len(records),
        "samples": tot_samples,
        "libraries": tot_libs,
        "bioprojects": len(bioprojects),
        "samples_with_coordinates": with_coords,
        "samples_with_date": with_date,
        "samples_shared": shared_samples,
        "studies_with_samples": sum(1 for r in records if r["samples"]),
        "studies_with_libraries": sum(1 for r in records if r["libraries"]),
        "access": {"fulltext": acc["fulltext"], "no_fulltext": acc["no_fulltext"],
                   "no_publication": acc["no_publication"]},
        "faire_version": "1.0.2",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1))

    n_cells = len({k for c in grid.values() for k in c})
    (out / "grid.json").write_text(json.dumps({"cell": CELL, "cols": int(360 / CELL), "rows": int(180 / CELL)}))

    fill = [{"table": r["table"], "term": r["term"], "section": r["section"], "req": r["requirement"],
             "rows": int(r["rows"]), "pct": float(r["pct_present"])} for r in fill_rows]
    (out / "fill.json").write_text(json.dumps(fill, separators=(",", ":")))

    by = collections.defaultdict(collections.Counter)
    for s, r in srcrows.items():
        g = source_group(r)
        if s in exported:
            status = "export"
        elif r.get("canonical_status") == "merged":
            status = "merged"
        elif r.get("marine_relevance_status") == "not_relevant":
            status = "not_marine"
        else:
            status = "other"
        by[g][status] += 1
    for rec in records:
        if rec["id"] not in srcrows:
            by["No seed row"]["export"] += 1
    samples_by = collections.Counter()
    for rec in records:
        samples_by[rec["source"]] += rec["samples"]
    sources = [{"source": g, **{k: by[g][k] for k in ("export", "not_marine", "merged", "other")},
                "samples": samples_by[g]} for g in SOURCE_ORDER if g in by]
    (out / "sources.json").write_text(json.dumps(sources, indent=1))

    land = json.loads((ROOT / "reference/natural_earth/ne_110m_land.geojson").read_text())
    rings = []
    for f in land["features"]:
        geom = f["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        for poly in polys:
            rings.append([[round(x, 1), round(y, 1)] for x, y in poly[0]])
    (out / "land.json").write_text(json.dumps(rings, separators=(",", ":")))

    print(json.dumps(summary))
    print(f"wrote {out}: {len(records):,} studies, {n_cells:,} map cells")


if __name__ == "__main__":
    main()
