"""Pipeline overview figure for the Methods (figures/pipeline.png).

Usage: python scripts/explore/plot_pipeline.py [OUT_DIR]

Counts are copied from docs/pipeline_overview.md and explore.md (export
faire_2026-12-04_strict); nothing is read from the data. No title in the
image: the caption goes in the paper (user preference).
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402
from matplotlib.transforms import Bbox  # noqa: E402

plt.rcParams.update({"font.family": "Arial", "font.size": 6.5})

INK, INK_2 = "#0b0b0b", "#52514e"
SURFACE = "#ffffff"
EDGE = "#a9a8a1"
FILL = "#f4f4f1"
ACCENT = "#2a78d6"
ACCENT_FILL = "#e6f0fb"

W_IN, H_IN = 7.2, 8.4
Y_MAX = 120.0
UNIT_PT = H_IN * 72 / Y_MAX  # points per y unit
HEAD_PT, BODY_PT = 7.5, 6.5
LINE = 1.32  # line spacing
PAD_TOP, PAD_BOTTOM, GAP_HEAD = 1.3, 1.1, 0.5


def box_height(n_body: int) -> float:
    return PAD_TOP + HEAD_PT * LINE / UNIT_PT + GAP_HEAD + n_body * BODY_PT * LINE / UNIT_PT + PAD_BOTTOM


def draw_box(ax, x0, y_top, w, head, body, h=None, style="plain"):
    """Box with its top-left corner at (x0, y_top). Returns (x0, y_bottom, w, h)."""
    h = h or box_height(len(body))
    edge, fill, lw = {"plain": (EDGE, FILL, 0.6), "out": (ACCENT, ACCENT_FILL, 1.0),
                      "side": (EDGE, SURFACE, 0.6)}[style]
    ax.add_patch(FancyBboxPatch((x0, y_top - h), w, h, boxstyle="round,pad=0,rounding_size=0.9",
                                linewidth=lw, edgecolor=edge, facecolor=fill,
                                linestyle="--" if style == "side" else "-"))
    tx = x0 + 1.4
    y = y_top - PAD_TOP
    ax.text(tx, y, head, ha="left", va="top", fontsize=HEAD_PT, fontweight="bold", color=INK)
    y -= HEAD_PT * LINE / UNIT_PT + GAP_HEAD
    for line in body:
        ax.text(tx, y, line, ha="left", va="top", fontsize=BODY_PT, color=INK_2)
        y -= BODY_PT * LINE / UNIT_PT
    return x0, y_top - h, w, h


def arrow(ax, p, q, dashed=False, rad=0.0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=7, linewidth=0.8,
                                 color=INK_2, linestyle=(0, (3, 2)) if dashed else "-",
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))


def main(out_dir: Path) -> None:
    fig = plt.figure(figsize=(W_IN, H_IN), facecolor=SURFACE)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, Y_MAX)
    ax.axis("off")
    gap = 3.2  # vertical space between rows (room for arrows)

    # 1. Discovery
    top = Y_MAX - 1.5
    a1 = draw_box(ax, 1.5, top, 29, "Paper-first seeds",
                  ["Curated list of marine and", "freshwater eDNA papers", "3,624 DOIs"])
    a2 = draw_box(ax, 33.5, top, 33, "Repository crawls",
                  ["ENA, MGnify, JGI GOLD, Qiita, CNCB GSA", "marine and environmental filters",
                   "linked to papers: Europe PMC, Crossref,", "OpenAlex"])
    a3 = draw_box(ax, 69.5, top, 29, "Citation expansion",
                  ["PubMed papers that cite a", "BioProject or BioSample", "143 studies (then paused)"],
                  style="side")
    row_a_bottom = min(a1[1], a2[1], a3[1])

    # 2. Ingest and identity
    b = draw_box(ax, 12, row_a_bottom - gap, 76, "Ingest and identifier resolution: 10,100 studies",
                 ["Crossref, Europe PMC, OpenAlex, DataCite, NCBI BioProject / BioSample, ENA",
                  "Studies that share an identifier are merged into one"])
    for a in (a1, a2):
        arrow(ax, (a[0] + a[2] / 2, a[1]), (a[0] + a[2] / 2, b[1] + b[3]))
    arrow(ax, (a3[0] + a3[2] * 0.2, a3[1]), (a3[0] + a3[2] * 0.2, b[1] + b[3]))
    arrow(ax, (a3[0] + a3[2] * 0.5, b[1] + b[3]), (a3[0] + a3[2] * 0.5, a3[1]), dashed=True)

    # 3. Two sources of metadata
    c_top = b[1] - gap
    c2 = draw_box(ax, 51, c_top, 47.5, "Paper text",
                  ["Europe PMC open-access XML; open-access and", "user-supplied PDFs",
                   "Full text 5,165 | paywalled 1,131 | no paper 3,804"])
    d = draw_box(ax, 51, c2[1] - gap, 47.5, "Extraction from the Methods text",
                 ["Regular expressions: primers, instruments", "Language models: Qwen3-4B first pass; 28 method",
                  "fields re-extracted from 3,573 papers by Claude", "Sonnet 5.5 (3,015) and OpenAI Codex (558)",
                  "Every value checked against a verbatim quote"])
    c1 = draw_box(ax, 1.5, c_top, 46, "Repository metadata",
                  ["NCBI BioSample attributes: location, date, depth,", "environment, host, sample type",
                   "ENA runs: library strategy, instrument, files,", "checksums",
                   "JGI GOLD, CNCB GSA and Qiita sample records"])
    arrow(ax, (c1[0] + c1[2] / 2, b[1]), (c1[0] + c1[2] / 2, c1[1] + c1[3]))
    arrow(ax, (c2[0] + c2[2] / 2, b[1]), (c2[0] + c2[2] / 2, c2[1] + c2[3]))
    arrow(ax, (d[0] + d[2] / 2, c2[1]), (d[0] + d[2] / 2, d[1] + d[3]))

    # 4-7. Main line
    x0, w = 12, 76
    e = draw_box(ax, x0, d[1] - gap, w, "Mapping to FAIRe v1.0.2",
                 ["Raw facts become standardized values; source and evidence kept for each value"])
    arrow(ax, (c1[0] + c1[2] / 2, c1[1]), (c1[0] + c1[2] / 2, e[1] + e[3]))
    arrow(ax, (d[0] + d[2] / 2, d[1]), (d[0] + d[2] / 2, e[1] + e[3]))
    f = draw_box(ax, x0, e[1] - gap, w, "Integrity audit and curation",
                 ["Per-sample marine / freshwater screen; records fetched under the wrong accession removed",
                  "BioSamples beyond the 300-per-project limit fetched; 1,840 studies flagged not marine",
                  "Samples 1,009,474 before curation; 439,045 after"])
    g = draw_box(ax, x0, f[1] - gap, w, "Export and strict FAIRe correction",
                 ["Three FAIRe tables; 25 rules: controlled vocabularies, ENVO and OBI terms, units,",
                  "INSDC missing-value terms. Values outside FAIRe kept in extras files; every change logged"])
    h = draw_box(ax, x0, g[1] - gap, w, "Validation",
                 ["Profiler over every value; FAIRe-fier (CSIRO) on 30 random studies (1,289 samples)"])
    out = draw_box(ax, x0, h[1] - gap, w, "FAIRe dataset (export of 2026-12-04)",
                   ["7,605 studies | 9,234 study \u00d7 assay records | 439,045 samples | 386,851 sequencing runs"],
                   style="out")
    for p, q in ((e, f), (f, g), (g, h), (h, out)):
        arrow(ax, (50, p[1]), (50, q[1] + q[3]))

    # crop the empty bottom
    bottom_in = (out[1] - 1.5) / Y_MAX * H_IN
    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / "pipeline.png", dpi=300, facecolor=SURFACE,  # PNG only (user, 2026-12-04)
                bbox_inches=Bbox.from_extents(0, bottom_in, W_IN, H_IN))
    print(out_dir / "pipeline.png")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("figures"))
