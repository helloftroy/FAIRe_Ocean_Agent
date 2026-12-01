#!/usr/bin/env python3
"""Sampling density maps (2026-12-01): the same hexagon grid twice.
  a  samples per hexagon (log colour scale)
  b  independent studies per hexagon: distinct home studies (a sample
     shared by several studies counts only for its first
     internal_study_id, so reanalyses of the same data do not add up)
Hexagons are about 3 degrees across on a plain longitude/latitude grid
(cells cover less area towards the poles). Land: Natural Earth 1:110m.
No title baked in.

Writes OUT_DIR/sampling_density.{pdf,svg,png} and
OUT_DIR/sampling_density_cells.csv (one row per occupied hexagon).

Usage: python scripts/explore/plot_sampling_density.py STRICT_DIR OUT_DIR
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, LogNorm  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_dataset_overview import INK, INK_2, INK_3, LAND, LAND_EDGE, SURFACE, land_polygons  # noqa: E402

csv.field_size_limit(10**9)
plt.rcParams.update({"font.family": "Arial", "font.size": 7, "pdf.fonttype": 42, "svg.fonttype": "none"})

GRIDSIZE = 120  # hexagons across 360 degrees: ~3 degrees each
SAMPLES_CMAP = LinearSegmentedColormap.from_list("samples", ["#d6e6fa", "#7fb0ec", "#2a78d6", "#14448a", "#0a2149"])
STUDIES_CMAP = LinearSegmentedColormap.from_list("studies", ["#fbe5cc", "#f2b26b", "#d9731c", "#9a4a0c", "#4f2405"])


def read_points(strict: Path):
    lons, lats, studies = [], [], []
    ids: dict[str, int] = {}
    n = 0
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        n += 1
        try:
            lat, lon = float(r["decimalLatitude"]), float(r["decimalLongitude"])
        except ValueError:
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        home = r["internal_study_id"].split("|")[0]
        lons.append(lon)
        lats.append(lat)
        studies.append(ids.setdefault(home, len(ids)))
    return np.array(lons), np.array(lats), np.array(studies, dtype=float), n


def draw_panel(fig, rect, lons, lats, C, reduce, cmap, label, letter):
    ax = fig.add_axes(rect)
    for ring in land_polygons():
        xs, ys = zip(*ring)
        ax.fill(xs, ys, color=LAND, edgecolor=LAND_EDGE, linewidth=0.3, zorder=1)
    hb = ax.hexbin(lons, lats, C=C, reduce_C_function=reduce, gridsize=GRIDSIZE, extent=(-180, 180, -90, 90),
                   cmap=cmap, norm=LogNorm(), mincnt=1, linewidths=0.15, edgecolors=SURFACE, zorder=2,
                   rasterized=True)
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.set_aspect("equal")
    ticks_x, ticks_y = range(-180, 181, 60), range(-90, 91, 30)
    ax.set_xticks(list(ticks_x))
    ax.set_yticks(list(ticks_y))
    ax.set_xticklabels([f"{abs(v)}°{'W' if v < 0 else 'E' if v > 0 else ''}" for v in ticks_x])
    ax.set_yticklabels([f"{abs(v)}°{'S' if v < 0 else 'N' if v > 0 else ''}" for v in ticks_y])
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_linewidth(0.5)
        ax.spines[s].set_color(INK_3)
    ax.tick_params(colors=INK_2, labelsize=6.5, width=0.5, length=2.5)
    cax = fig.add_axes([rect[0] + rect[2] + 0.012, rect[1] + 0.06 * rect[3], 0.012, 0.88 * rect[3]])
    cb = fig.colorbar(hb, cax=cax)
    cb.locator = LogLocator(base=10)
    cb.formatter = FuncFormatter(lambda v, _: f"{v:,.0f}")
    cb.update_ticks()
    cb.outline.set_linewidth(0.4)
    cb.outline.set_edgecolor(INK_3)
    cb.ax.tick_params(labelsize=6, colors=INK_2, width=0.4, length=2)
    cb.set_label(label, fontsize=7, color=INK_2)
    fig.text(0.008, rect[1] + rect[3] + 0.012, letter, fontsize=9, fontweight="bold", color=INK)
    return hb


def main() -> None:
    strict, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    lons, lats, studies, n = read_points(strict)

    fig = plt.figure(figsize=(7.2, 7.0), facecolor=SURFACE)
    hs = draw_panel(fig, [0.06, 0.52, 0.84, 0.445], lons, lats, None, None, SAMPLES_CMAP,
                    "Samples per hexagon", "a")
    hb = draw_panel(fig, [0.06, 0.04, 0.84, 0.445], lons, lats, studies, lambda v: len(set(v)), STUDIES_CMAP,
                    "Independent studies per hexagon", "b")

    centers = hs.get_offsets()
    samples = hs.get_array()
    study_counts = dict(zip(map(tuple, hb.get_offsets()), hb.get_array()))
    with open(out / "sampling_density_cells.csv", "w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["hex_center_lon", "hex_center_lat", "samples", "studies"])
        for (x, y), s in zip(centers, samples):
            w.writerow([f"{x:.2f}", f"{y:.2f}", int(s), int(study_counts.get((x, y), 0))])
    for ext in ("pdf", "svg", "png"):
        fig.savefig(out / f"sampling_density.{ext}", dpi=300, facecolor=SURFACE)
    print(f"{n:,} samples, {len(lons):,} with coordinates, {len(set(studies)):,} studies, "
          f"{len(samples):,} occupied hexagons; max {int(samples.max()):,} samples and "
          f"{int(max(study_counts.values()))} studies in one hexagon; wrote {out}/sampling_density.*")


if __name__ == "__main__":
    main()
