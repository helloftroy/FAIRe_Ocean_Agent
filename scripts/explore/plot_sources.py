#!/usr/bin/env python3
"""Figure: where the studies came from (docs/pipeline_overview.md section
1d, 2026-12-04). Local; reads the cluster job's study_sources.csv
(cluster/run_source_counts.sbatch) and a strict export.

Each study is counted once: under its single discovery source, or under
"Several sources". Panel a: studies per source, split by what happened to
them (in the export / flagged not marine / merged into another study /
not exported for another reason: nothing mapped, or reanalysis of
another study's samples only). Panel b: samples in the export, each
counted once under the first of its studies that is in the export (as
source_table.py). No title baked in.

Writes OUT_DIR/study_sources.{pdf,svg,png} and study_sources.csv.

Usage: python scripts/explore/plot_sources.py STUDY_SOURCES_CSV STRICT_DIR OUT_DIR
"""
from __future__ import annotations

import collections
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

plt.rcParams.update({"font.family": "Arial", "font.size": 7, "pdf.fonttype": 42, "svg.fonttype": "none"})
csv.field_size_limit(10**9)

INK, INK_2, INK_3 = "#0b0b0b", "#52514e", "#8a8983"
SURFACE = "#ffffff"
C_EXPORT = "#2a78d6"
C_NOT_MARINE = "#5f5e59"
C_MERGED = "#a9a8a1"
C_OTHER = "#e3e2dc"

# (key, label, route); keys are seed_source values or the derived groups
ROWS = [
    ("mdp", "Seed DOI lists", "Paper first"),
    ("ena", "ENA", "Repository crawl"),
    ("mgnify", "MGnify", "Repository crawl"),
    ("gold", "JGI GOLD", "Repository crawl"),
    ("qiita", "Qiita", "Repository crawl"),
    ("cncb_gsa", "CNCB GSA", "Repository crawl"),
    ("mgrast", "MG-RAST", "Repository crawl"),
    ("expansion", "Citing papers", "Expansion"),
    ("several", "Several sources", "Other"),
    ("no seed row", "No seed row", "Other"),
]
STATUSES = [("export", "In export", C_EXPORT), ("not_marine", "Flagged not marine", C_NOT_MARINE),
            ("merged", "Merged into another study", C_MERGED),
            ("other", "Not exported: nothing mapped or reanalysis only", C_OTHER)]


def group(r: dict) -> str:
    if r["sources"]:
        # the small hand lists ("usual", "m3") count with the DOI list (user, 2026-12-04)
        ks = sorted({"mdp" if k in ("usual", "m3") else k for k in r["sources"].split("|")})
        return "several" if len(ks) > 1 else ks[0]
    return "expansion" if r["discovery_trigger"] else "no seed row"


def main() -> None:
    sources_csv, strict, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    access = {r["study_id"]: r["access"] for r in csv.DictReader(open(strict / "study_access.csv", newline=""))}
    out.mkdir(parents=True, exist_ok=True)
    studies = {r["study_id"]: r for r in csv.DictReader(open(sources_csv, newline=""))}
    exported = {r["internal_study_id"] for r in csv.DictReader(open(strict / "projectMetadata.csv", newline=""))}
    samples = collections.Counter()
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        home = next((s for s in r["internal_study_id"].split("|") if s in exported), None)
        if home:
            samples[home] += 1

    counts = collections.defaultdict(collections.Counter)
    for sid, r in studies.items():
        g = group(r)
        if sid in exported:
            st = "export"
        elif r["canonical_status"] == "merged":
            st = "merged"
        elif r["marine_relevance_status"] == "not_relevant":
            st = "not_marine"
        else:
            st = "other"
        counts[g][st] += 1
        if st == "export":
            counts[g]["export_" + access.get(sid, "unknown")] += 1
        counts[g]["samples"] += samples[sid]
    unknown = set(counts) - {k for k, _, _ in ROWS}
    if unknown:
        raise SystemExit(f"source groups without a row: {sorted(unknown)}")

    with open(out / "study_sources.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        acc_cols = ["export_fulltext", "export_no_fulltext", "export_no_publication"]
        w.writerow(["source", "route", "studies", "export", "not_marine", "merged", "other", "export_samples",
                    "export_full_text", "export_paywalled", "export_no_paper"])
        for k, label, route in ROWS:
            c = counts[k]
            w.writerow([label, route, sum(c[s] for s, _, _ in STATUSES)] + [c[s] for s, _, _ in STATUSES] + [c["samples"]]
                       + [c[a] for a in acc_cols])
        tot = collections.Counter()
        for c in counts.values():
            tot.update(c)
        w.writerow(["Total", "", sum(tot[s] for s, _, _ in STATUSES)] + [tot[s] for s, _, _ in STATUSES] + [tot["samples"]]
                   + [tot[a] for a in acc_cols])

    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(7.2, 3.3), gridspec_kw={"width_ratios": [1.55, 1], "wspace": 0.08},
                                     facecolor=SURFACE)
    # rows top to bottom, with a gap between routes
    ys, y, prev = [], 0.0, None
    for _, _, route in ROWS:
        if prev is not None and route != prev:
            y += 0.45
        ys.append(y)
        y += 1
        prev = route
    h = 0.72
    max_studies = max(sum(counts[k][s] for s, _, _ in STATUSES) for k, _, _ in ROWS)
    for (k, label, _), yy in zip(ROWS, ys):
        c = counts[k]
        left = 0
        for s, _, col in STATUSES:
            if c[s]:
                ax_a.barh(yy, c[s], left=left, height=h, color=col, edgecolor=SURFACE, linewidth=0.6)
            left += c[s]
        txt = f"{c['export']:,} of {left:,}" if left else "0 (never loaded)"
        ax_a.text(left + max_studies * 0.012, yy, txt, va="center", ha="left", color=INK_2, fontsize=6.5)
        n = c["samples"]
        if n:
            ax_b.barh(yy, n, height=h, color=C_EXPORT)
        ax_b.text(n + 2500, yy, f"{n:,}", va="center", ha="left", color=INK_2, fontsize=6.5)

    for ax in (ax_a, ax_b):
        ax.set_ylim(ys[-1] + 0.7, -0.7)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color(INK_3)
        ax.tick_params(colors=INK_2, length=2.5, width=0.6)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax_a.set_yticks(ys, [label for _, label, _ in ROWS], color=INK)
    ax_a.tick_params(axis="y", length=0)
    ax_b.set_yticks(ys, [""] * len(ys))
    ax_b.tick_params(axis="y", length=0)
    ax_a.set_xlim(0, max_studies * 1.28)
    ax_b.set_xlim(0, max(counts[k]["samples"] for k, _, _ in ROWS) * 1.3)
    ax_a.set_xlabel("Studies", color=INK_2)
    ax_b.set_xlabel("Samples in the export", color=INK_2)
    # route brackets on the left of panel a
    for route in dict.fromkeys(r for _, _, r in ROWS):
        idx = [i for i, (_, _, r) in enumerate(ROWS) if r == route]
        top, bot = ys[idx[0]] - 0.4, ys[idx[-1]] + 0.4
        x = -0.43
        ax_a.annotate("", xy=(x, top), xytext=(x, bot), xycoords=("axes fraction", "data"),
                      arrowprops={"arrowstyle": "-", "color": INK_3, "lw": 0.6})
        ax_a.text(x - 0.015, (top + bot) / 2, route, transform=ax_a.get_yaxis_transform(), rotation=90,
                  va="center", ha="right", color=INK_2, fontsize=6.5)
    ax_a.text(-0.02, 1.03, "a", transform=ax_a.transAxes, fontsize=9, fontweight="bold", ha="right", va="bottom")
    ax_b.text(-0.02, 1.03, "b", transform=ax_b.transAxes, fontsize=9, fontweight="bold", ha="right", va="bottom")
    fig.legend(handles=[Patch(color=col, label=lab) for _, lab, col in STATUSES], loc="upper center",
               ncol=4, frameon=False, bbox_to_anchor=(0.55, 1.0), fontsize=6.5, handlelength=1.1, columnspacing=1.2)
    fig.subplots_adjust(left=0.27, right=0.97, top=0.84, bottom=0.13)
    fig.savefig(out / "study_sources.png", dpi=300, facecolor=SURFACE)  # PNG only (user, 2026-12-04)
    print(open(out / "study_sources.csv").read())


if __name__ == "__main__":
    main()
