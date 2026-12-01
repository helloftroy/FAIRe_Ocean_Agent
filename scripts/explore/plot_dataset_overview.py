#!/usr/bin/env python3
"""What kinds of samples are in the dataset? Five panels (2026-12-01):
  a  where, sample density: one dot per sampling location (lat/lon
     rounded to 0.1 deg), coloured by its number of samples (log)
  b  where, study density: the same dots coloured by the number of
     independent studies there (distinct home studies, log)
  c  when: samples per collection year (eventDate)
  d  what: sample type, from env_medium (then env_local_scale /
     env_broad_scale / host_species), grouped into broad classes
  e  which marker: the study's target gene(s), per sample
All panels count samples (sampleMetadata rows); controls are their own
sample-type class. A sample shared by several studies counts once, under
its home study (the first internal_study_id). Denser dots are drawn on
top. No title baked in.

Writes OUT_DIR/dataset_overview.{pdf,svg,png} and
OUT_DIR/dataset_overview_counts.csv (every bar's count; one row per map
location with its samples and studies).

Land outlines: Natural Earth 1:110m land v5.1.2 (public domain),
reference/natural_earth/ne_110m_land.geojson.

Usage: python scripts/explore/plot_dataset_overview.py STRICT_DIR OUT_DIR
"""
from __future__ import annotations

import collections
import csv
import json
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, LogNorm  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator  # noqa: E402

csv.field_size_limit(10**9)
plt.rcParams.update({"font.family": "Arial", "font.size": 7, "pdf.fonttype": 42, "svg.fonttype": "none"})

INK, INK_2, INK_3 = "#0b0b0b", "#52514e", "#8a8983"
SURFACE = "#ffffff"
C_BAR = "#2a78d6"       # sequential/categorical slot 1: one hue for every bar
C_NONE = "#c9c8c1"      # neutral: not reported
LAND = "#e7e6e1"
LAND_EDGE = "#c9c8c1"
LAND_FILE = Path(__file__).resolve().parents[2] / "reference/natural_earth/ne_110m_land.geojson"

NOT_REPORTED = "Not reported"
SAMPLES_CMAP = LinearSegmentedColormap.from_list("samples", ["#c4dbf7", "#7fb0ec", "#2a78d6", "#14448a", "#0a2149"])
STUDIES_CMAP = LinearSegmentedColormap.from_list("studies", ["#f8d6b0", "#f2b26b", "#d9731c", "#9a4a0c", "#4f2405"])


def present(v: str) -> bool:
    v = (v or "").strip().lower()
    return bool(v) and not v.startswith(("missing", "not applicable", "not provided", "not collected"))


MARINE = re.compile(r"marine|ocean|sea\b|seawater|sea water|coast|pelagic|neritic|abyss|bathy|trench|reef|"
                    r"photic|hadal|continental (shelf|slope|margin)|gulf|bay\b|lagoon|saline", re.I)
BRACKISH = re.compile(r"estuar|brackish|mangrove|salt ?marsh|tidal flat|intertidal", re.I)
FRESH = re.compile(r"fresh ?water|lake|river|stream|pond|reservoir|creek|wetland|glacier|lotic|lentic", re.I)
HOST = re.compile(r"fecal|faec|feces|gut|intestin|stomach|tissue|mucus|mucous|gill|skin|host|"
                  r"animal-associated|cnidarian|sponge|coral\b|other: coral|seagrass|leaf|root|rhizo|blood|"
                  r"organism|symbiont|digestive", re.I)
VENT = re.compile(r"hydrothermal|vent|seep|brine|subsurface|shale|groundwater|aquifer|borehole|"
                  r"produced fluid|\boil\b|hypersaline anoxic|mud volcano|deep biosphere", re.I)
SEDIMENT = re.compile(r"sediment|mud\b|sand|silt|clay|ooze", re.I)
WATER = re.compile(r"water|fluid|plankton|seston|column|photic", re.I)
SOILISH = re.compile(r"soil|ice|snow|biofilm|mat\b|microbial mat|rock|biocrust|dust|air", re.I)

SAMPLE_TYPES = [
    "Seawater", "Estuarine & brackish water", "Freshwater", "Water, habitat not stated",
    "Marine sediment", "Estuarine & freshwater sediment", "Sediment, habitat not stated",
    "Host-associated", "Vents, seeps & subsurface", "Soil, biofilm & other",
    "Controls", NOT_REPORTED,
]


def sample_type(r: dict[str, str]) -> str:
    cat = r["samp_category"].lower()
    if "control" in cat or "ctrl" in cat:
        return "Controls"
    medium = r["env_medium"] if present(r["env_medium"]) else ""
    context = " ".join(r[k] for k in ("env_local_scale", "env_broad_scale") if present(r[k]))
    text = f"{medium} {context}"
    if not text.strip():
        return "Host-associated" if present(r["host_species"]) else NOT_REPORTED
    if VENT.search(text):
        return "Vents, seeps & subsurface"
    habitat_medium = SEDIMENT.search(medium) or WATER.search(medium) or FRESH.search(medium) or MARINE.search(medium)
    if HOST.search(medium) or (not medium and HOST.search(context)) or (
            present(r["host_species"]) and not habitat_medium):
        return "Host-associated"
    if SEDIMENT.search(medium) or (not medium and SEDIMENT.search(context)):
        if BRACKISH.search(text) or FRESH.search(text):
            return "Estuarine & freshwater sediment"
        if MARINE.search(text):
            return "Marine sediment"
        return "Sediment, habitat not stated"
    if WATER.search(medium) or (not medium and WATER.search(context)) or MARINE.search(medium) or FRESH.search(medium):
        if BRACKISH.search(text):
            return "Estuarine & brackish water"
        if MARINE.search(text):
            return "Seawater"
        if FRESH.search(text):
            return "Freshwater"
        return "Water, habitat not stated"
    if SOILISH.search(text):
        return "Soil, biofilm & other"
    if MARINE.search(text):
        return "Seawater"
    if FRESH.search(text):
        return "Freshwater"
    return "Soil, biofilm & other"


GENES = [("16S rRNA", r"16S"), ("18S rRNA", r"18S"), ("COI", r"\bCOI\b|cox1|CO1\b"), ("12S rRNA", r"12S"),
         ("ITS", r"\bITS"), ("23S / 28S rRNA", r"23S|28S|LSU"), ("Other marker", r".")]
GENE_ORDER = [g for g, _ in GENES] + ["Several markers", "Metagenome (no marker)", NOT_REPORTED]


def study_marker(target_genes: list[str], assay_types: list[str]) -> str:
    found = []
    for tg in target_genes:
        for item in tg.split(" | "):
            if not present(item):
                continue
            for name, pat in GENES:
                if re.search(pat, item, re.I):
                    if name not in found:
                        found.append(name)
                    break
    if len(found) > 1:
        return "Several markers"
    if found:
        return found[0]
    if any("metagenom" in a.lower() for a in assay_types):
        return "Metagenome (no marker)"
    return NOT_REPORTED


def land_polygons():
    for f in json.loads(LAND_FILE.read_text())["features"]:
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for p in polys:
            yield p[0]


def hbar(ax, labels, counts, total, xlabel):
    y = range(len(labels))[::-1]
    colors = [C_NONE if lab == NOT_REPORTED else C_BAR for lab in labels]
    pct = [100 * c / total for c in counts]
    ax.barh(list(y), pct, height=0.68, color=colors, edgecolor=SURFACE, linewidth=0.6)
    for yi, p, c in zip(y, pct, counts):
        ax.text(p + 0.8, yi, f"{p:.0f}%  ({c:,})" if p >= 0.5 else f"<1%  ({c:,})",
                va="center", ha="left", fontsize=6, color=INK_2)
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels, fontsize=7, color=INK)
    ax.set_xlim(0, max(pct) * 1.45)
    ax.set_xlabel(xlabel, fontsize=7, color=INK_2)
    style(ax)
    ax.tick_params(axis="y", length=0)


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_linewidth(0.5)
        ax.spines[s].set_color(INK_3)
    ax.tick_params(colors=INK_2, labelsize=6.5, width=0.5, length=2.5)


def density_map(fig, rect, sites, values, cmap, label):
    ax = fig.add_axes(rect)
    for ring in land_polygons():
        xs, ys = zip(*ring)
        ax.fill(xs, ys, color=LAND, edgecolor=LAND_EDGE, linewidth=0.3, zorder=1)
    order = sorted(sites, key=lambda s: values[s])  # densest drawn last, on top
    sc = ax.scatter([s[1] for s in order], [s[0] for s in order], c=[values[s] for s in order], s=2.6,
                    cmap=cmap, norm=LogNorm(vmin=1, vmax=max(values.values())), linewidths=0, zorder=2,
                    rasterized=True)
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.set_aspect("equal")
    ax.set_xticks(range(-180, 181, 60))
    ax.set_yticks(range(-90, 91, 30))
    ax.set_xticklabels([f"{abs(v)}°{'W' if v < 0 else 'E' if v > 0 else ''}" for v in range(-180, 181, 60)])
    ax.set_yticklabels([f"{abs(v)}°{'S' if v < 0 else 'N' if v > 0 else ''}" for v in range(-90, 91, 30)])
    style(ax)
    cax = fig.add_axes([rect[0] + rect[2] + 0.012, rect[1] + 0.08 * rect[3], 0.012, 0.84 * rect[3]])
    cb = fig.colorbar(sc, cax=cax)
    cb.locator = LogLocator(base=10)
    cb.formatter = FuncFormatter(lambda v, _: f"{v:,.0f}")
    cb.update_ticks()
    cb.outline.set_linewidth(0.4)
    cb.outline.set_edgecolor(INK_3)
    cb.ax.tick_params(labelsize=6, colors=INK_2, width=0.4, length=2)
    cb.set_label(label, fontsize=7, color=INK_2)
    return ax


def main() -> None:
    strict, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    genes, assays = collections.defaultdict(list), collections.defaultdict(list)
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        genes[r["internal_study_id"]].append(r["target_gene"])
        assays[r["internal_study_id"]].append(r["assay_type"])
    marker = {s: study_marker(genes[s], assays[s]) for s in genes}

    n = 0
    sites = collections.Counter()
    site_studies = collections.defaultdict(set)
    years = collections.Counter()
    types = collections.Counter()
    markers = collections.Counter()
    no_loc = no_year = 0
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        n += 1
        try:
            lat, lon = float(r["decimalLatitude"]), float(r["decimalLongitude"])
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                key = (round(lat, 1), round(lon, 1))
                sites[key] += 1
                site_studies[key].add(r["internal_study_id"].split("|")[0])
            else:
                no_loc += 1
        except ValueError:
            no_loc += 1
        y = r["eventDate"][:4]
        if y.isdigit():
            years[int(y)] += 1
        else:
            no_year += 1
        types[sample_type(r)] += 1
        markers[marker.get(r["internal_study_id"].split("|")[0], NOT_REPORTED)] += 1

    n_studies = {s: len(v) for s, v in site_studies.items()}
    fig = plt.figure(figsize=(7.2, 10.0), facecolor=SURFACE)
    # a, b: maps
    ax = density_map(fig, [0.06, 0.695, 0.84, 0.29], sites, sites, SAMPLES_CMAP, "Samples per location")
    ax.text(-178, -86, f"{len(sites):,} locations (0.1°), {n - no_loc:,} samples; "
            f"{no_loc:,} samples ({100 * no_loc / n:.0f}%) without coordinates",
            fontsize=6, color=INK_2, ha="left", va="bottom")
    ax = density_map(fig, [0.06, 0.37, 0.84, 0.29], sites, n_studies, STUDIES_CMAP, "Independent studies per location")
    ax.text(-178, -86, f"{len({s for v in site_studies.values() for s in v}):,} studies with coordinates; "
            f"a sample shared by several studies counts for its home study",
            fontsize=6, color=INK_2, ha="left", va="bottom")

    # c: years
    ax = fig.add_axes([0.08, 0.065, 0.32, 0.25])
    first, last = 1990, 2026  # export date 2026-11-30: later years are invalid
    early = sum(c for y, c in years.items() if y < first)
    future = sum(c for y, c in years.items() if y > last)
    xs = list(range(first, last + 1))
    ax.bar(xs, [years.get(x, 0) / 1000 for x in xs], width=0.82, color=C_BAR, edgecolor=SURFACE, linewidth=0.4)
    ax.set_xlabel("Collection year", fontsize=7, color=INK_2)
    ax.set_ylabel("Samples (thousands)", fontsize=7, color=INK_2)
    ax.set_xlim(first - 1, last + 1)
    style(ax)
    ax.text(0.02, 0.98, f"before {first}: {early:,} samples\nafter {last} (invalid): {future:,}\nno date: {no_year:,} ({100 * no_year / n:.0f}%)",
            transform=ax.transAxes, fontsize=6, color=INK_2, va="top")

    # d: sample type, e: marker
    ax = fig.add_axes([0.665, 0.195, 0.20, 0.125])
    hbar(ax, SAMPLE_TYPES, [types[t] for t in SAMPLE_TYPES], n, "% of samples")
    ax = fig.add_axes([0.665, 0.055, 0.20, 0.095])
    hbar(ax, GENE_ORDER, [markers[g] for g in GENE_ORDER], n, "% of samples")

    for x, y, letter in ((0.005, 0.99, "a"), (0.005, 0.665, "b"), (0.005, 0.315, "c"), (0.445, 0.315, "d"),
                         (0.445, 0.165, "e")):
        fig.text(x, y, letter, fontsize=9, fontweight="bold", color=INK, va="top")
    for ext in ("pdf", "svg", "png"):
        fig.savefig(out / f"dataset_overview.{ext}", dpi=300, facecolor=SURFACE)

    with open(out / "dataset_overview_counts.csv", "w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["panel", "category", "samples", "studies"])
        w.writerow(["a", "distinct_locations_0.1deg", len(sites)])
        for (la, lo), k in sorted(sites.items(), key=lambda kv: -kv[1]):
            w.writerow(["a_b_location", f"{la},{lo}", k, n_studies[(la, lo)]])
        w.writerow(["a", "samples_with_coordinates", n - no_loc])
        w.writerow(["a", "samples_without_coordinates", no_loc])
        for y in sorted(years):
            w.writerow(["c", y, years[y]])
        w.writerow(["c", "no_date", no_year])
        for t in SAMPLE_TYPES:
            w.writerow(["d", t, types[t]])
        for g in GENE_ORDER:
            w.writerow(["e", g, markers[g]])
    print(f"{n:,} samples; wrote {out}/dataset_overview.*")


if __name__ == "__main__":
    main()
