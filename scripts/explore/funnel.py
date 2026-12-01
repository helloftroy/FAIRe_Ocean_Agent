#!/usr/bin/env python3
"""Reproducibility funnel (explore.md A1, 2026-11-30): of the amplicon
(metabarcoding) studies with deposited samples, how many report each of ten
basics needed to repeat the study or reuse its data, and all of them?

Population: studies with >= 1 sample row in the strict export that are
amplicon studies. With LIBRARY_STRATEGY_CSV (scripts/explore/
detail_sources.py): any ENA run with library_strategy AMPLICON. Without it:
assay_type contains "metabarcoding" (paper-derived, so only studies with a
readable paper qualify).

A study "reports" a sample-level term if any of its samples has a value
(FAIRe value or other:), a project-level term if any of its assay rows has
one: the lenient, best-case reading. Filter pore size applies only to
water studies (most samples water, by the sample-type classes of
plot_dataset_overview.py); other studies count it as satisfied.

Primers (2026-11-30, user decision): a primer counts as reported if its
sequence OR its name is given (pcr_primer_forward or
pcr_primer_name_forward); a named primer can be looked up.

Panels: a, all amplicon studies; b, those whose paper full text we have.
Each field: pale bar = share reporting that field; dark bar = share
reporting it and every field above it. No title baked in.

Writes OUT_DIR/funnel.{pdf,svg,png} and OUT_DIR/funnel.csv.
Usage: python scripts/explore/funnel.py STRICT_DIR OUT_DIR [LIBRARY_STRATEGY_CSV]
"""
from __future__ import annotations

import collections
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plot_dataset_overview import sample_type, present  # noqa: E402

csv.field_size_limit(10**9)
plt.rcParams.update({"font.family": "Arial", "font.size": 7, "pdf.fonttype": 42, "svg.fonttype": "none"})
INK, INK_2, INK_3, SURFACE = "#0b0b0b", "#52514e", "#8a8983", "#ffffff"
C_ALL = "#b7d3f6"   # blue step 150: share reporting the field
C_CUM = "#2a78d6"   # blue step 450: share reporting it and all above

FIELDS = [  # (label, table, term)
    ("Latitude / longitude", "sample", "decimalLatitude"),
    ("Collection date", "sample", "eventDate"),
    ("Target gene", "project", "target_gene"),
    ("Sequencing platform", "project", "platform"),
    ("Forward primer", "project", "pcr_primer_forward"),
    ("Reverse primer", "project", "pcr_primer_reverse"),
    ("Extraction kit", "sample", "nucl_acid_ext_kit"),
    ("Filter pore size (water)", "sample", "size_frac"),
    ("Volume / mass extracted", "sample", "samp_vol_we_dna_ext"),
    ("Negative controls", "project", "neg_cont_0_1"),
]
ALSO = {"pcr_primer_forward": "pcr_primer_name_forward",  # name counts too
        "pcr_primer_reverse": "pcr_primer_name_reverse"}
WATER = {"Seawater", "Estuarine & brackish water", "Freshwater", "Water, habitat not stated"}


def reported(v: str) -> bool:
    return present(v) and v.strip() != "0"   # neg_cont_0_1 = 0: no controls


def main() -> None:
    strict, out = Path(sys.argv[1]), Path(sys.argv[2])
    lib_csv = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    out.mkdir(parents=True, exist_ok=True)
    access = {r["study_id"]: r["access"] for r in csv.DictReader(open(strict / "study_access.csv"))}

    has = collections.defaultdict(set)
    metabarcoding = set()
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        s = r["internal_study_id"]
        if "metabarcoding" in r["assay_type"]:
            metabarcoding.add(s)
        for _, table, term in FIELDS:
            if table == "project" and (reported(r[term]) or (term in ALSO and reported(r[ALSO[term]]))):
                has[s].add(term)
    types = collections.defaultdict(collections.Counter)
    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        s = r["internal_study_id"].split("|")[0]
        types[s][sample_type(r)] += 1
        for _, table, term in FIELDS:
            if table == "sample" and reported(r[term]):
                has[s].add(term)
    if lib_csv:
        amplicon = {r["study_id"] for r in csv.DictReader(open(lib_csv)) if r["library_strategy"].upper() == "AMPLICON"}
        definition = "ENA library_strategy AMPLICON"
    else:
        amplicon = metabarcoding
        definition = "assay_type metabarcoding (paper-derived)"
    population = sorted(s for s in types if s in amplicon)
    water = {s for s in population if types[s].most_common(1)[0][0] in WATER}

    def counts(studies):
        alive, rows = set(studies), []
        for label, _, term in FIELDS:
            ok = {s for s in studies if term in has[s] or (term == "size_frac" and s not in water)}
            alive &= ok
            rows.append((label, term, len(ok), len(alive)))
        return rows

    panels = [("a", "All amplicon studies with samples", population),
              ("b", "Amplicon studies with the paper's full text", [s for s in population if access.get(s) == "fulltext"])]
    results = [(letter, name, len(st), counts(st)) for letter, name, st in panels]

    with open(out / "funnel.csv", "w", newline="") as h:
        w = csv.writer(h)
        w.writerow(["panel", "population", "studies", "field", "term", "reporting", "pct_reporting",
                    "cumulative", "pct_cumulative", "definition"])
        for letter, name, n, rows in results:
            for label, term, k, c in rows:
                w.writerow([letter, name, n, label, term, k, round(100 * k / n, 1), c, round(100 * c / n, 1), definition])

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1), facecolor=SURFACE, sharey=True)
    fig.subplots_adjust(left=0.2, right=0.97, top=0.84, bottom=0.14, wspace=0.12)
    for ax, (letter, name, n, rows) in zip(axes, results):
        y = list(range(len(rows)))[::-1]
        ind = [100 * k / n for _, _, k, _ in rows]
        cum = [100 * c / n for _, _, _, c in rows]
        ax.barh(y, ind, height=0.72, color=C_ALL, linewidth=0)
        ax.barh(y, cum, height=0.72, color=C_CUM, linewidth=0)
        for yi, i, c in zip(y, ind, cum):
            ax.text(c + 1, yi, f"{c:.0f}%" if c >= 1 else f"{c:.1f}%", va="center", ha="left", fontsize=6.5,
                    color=INK, fontweight="bold")
            if i - c > 12:
                ax.text(i + 1, yi, f"{i:.0f}%", va="center", ha="left", fontsize=6, color=INK_2)
        ax.set_yticks(y)
        ax.set_yticklabels([r[0] for r in rows], fontsize=7, color=INK)
        ax.set_xlim(0, 105)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xlabel(f"% of studies (n = {n:,})", fontsize=7, color=INK_2)
        ax.text(0, 1.03, name, transform=ax.transAxes, fontsize=7, color=INK_2, ha="left", va="bottom")
        ax.text(-0.02 if letter == "b" else -0.36, 1.03, letter, transform=ax.transAxes, fontsize=9,
                fontweight="bold", color=INK, ha="right", va="bottom")
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_linewidth(0.5)
            ax.spines[s].set_color(INK_3)
        ax.tick_params(colors=INK_2, labelsize=6.5, width=0.5, length=2.5)
        ax.tick_params(axis="y", length=0)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=C_ALL, label="Reports this field"),
                        Patch(color=C_CUM, label="Reports this field and every field above it")],
               loc="upper center", ncol=2, frameon=False, fontsize=7, bbox_to_anchor=(0.58, 1.0),
               handlelength=1.2, handleheight=0.8)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(out / f"funnel.{ext}", dpi=300, facecolor=SURFACE)
    for letter, name, n, rows in results:
        print(letter, name, n, "->", rows[-1][3], f"({100 * rows[-1][3] / n:.1f}%)")
    print(f"population: {definition}; water studies: {len(water)}")


if __name__ == "__main__":
    main()
