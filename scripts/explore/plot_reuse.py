"""Data reuse map: how many later papers mention each study's BioProject
(2026-12-12). Writes figures/reuse.png, figures/reuse_by_study.csv and
figures/reuse_classes.csv. No "most mentioned" panel: the top of
reuse_by_study.csv is led by JGI GOLD hub records whose titles do not
match their samples (explore.md A2j), so it is not shown until those
are cleaned.

Usage:
  python scripts/explore/plot_reuse.py [--site-data site/data]
      [--mentions data/seed_discovery/europepmc_bulk/accessions/bioproject.csv]
      [--doi-pmid data/audits/reuse/doi_pmid.csv] [--titles data/audits/study_titles.csv]
      [--out figures]

Reuse of a study = distinct papers that Europe PMC text-mining finds
mentioning any of the study's BioProject accessions (bioproject.csv,
Europe PMC bulk download of 2026-08-22), minus the study's own paper
(its DOI turned into PubMed / Europe PMC IDs, doi_pmid.csv). Europe PMC
mines open-access full text, so papers that are not open access are
missed and the counts are lower bounds. Studies with no BioProject cannot
be checked and are left off the map.

Samples come from site/data/studies.json (each study's samples per 1
degree cell; a shared sample counts once, under its home study). A cell
takes the highest reuse class among the studies with samples in it, so
reused datasets stay visible where they overlap others.

This is not the paused citation expansion (DISCOVER_CITING_STUDIES, NCBI
PubMed links from each BioProject and BioSample); that would add papers
linked by NCBI but not mentioned in open-access text.
"""

import argparse
import collections
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402
from matplotlib.patches import Patch, Polygon  # noqa: E402

plt.rcParams.update({"font.family": "Arial", "font.size": 7})
INK, INK_2, INK_3 = "#0b0b0b", "#52514e", "#8a8983"
SURFACE = "#ffffff"
LAND = "#e6e5e0"
NONE = "#c9c8c2"
# sequential blue, light to dark (one hue: magnitude)
CLASSES = [("0", 0, 0, NONE), ("1", 1, 1, "#9ec5ee"), ("2–4", 2, 4, "#4f94dd"),
           ("5–9", 5, 9, "#2264b0"), ("10 or more", 10, 10**9, "#0b3a73")]


def cls(n: int) -> int:
    return next(i for i, (_, lo, hi, _) in enumerate(CLASSES) if lo <= n <= hi)


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser()
    ap.add_argument("--site-data", default=str(root / "site/data"))
    ap.add_argument("--mentions", default=str(root / "data/seed_discovery/europepmc_bulk/accessions/bioproject.csv"))
    ap.add_argument("--doi-pmid", default=str(root / "data/audits/reuse/doi_pmid.csv"))
    ap.add_argument("--titles", default=str(root / "data/audits/study_titles.csv"))
    ap.add_argument("--out", default=str(root / "figures"))
    a = ap.parse_args()

    papers = collections.defaultdict(set)
    for r in csv.DictReader(open(a.mentions, newline="")):
        papers[r["bioproject"].strip('"')].add(r["EXTID"])
    own = {r["doi"]: set(r["ids"].split()) for r in csv.DictReader(open(a.doi_pmid, newline=""))}
    titles = {r["study_id"]: r["title"] for r in csv.DictReader(open(a.titles, newline=""))} if Path(a.titles).exists() else {}
    studies = json.loads((Path(a.site_data) / "studies.json").read_text())
    grid = json.loads((Path(a.site_data) / "grid.json").read_text())

    rows = []
    cell_cls = {}
    cell_samples = collections.Counter()
    by_class = collections.defaultdict(lambda: [0, 0, 0])  # studies, samples, samples mapped
    for s in studies:
        if not s["bioprojects"]:
            continue
        mentioning = set().union(*(papers.get(p, set()) for p in s["bioprojects"]))
        own_ids = own.get((s.get("doi") or "").lower(), set())
        later = mentioning - own_ids
        n = len(later)
        k = cls(n)
        mapped = sum(s["cells"][1::2])
        by_class[k][0] += 1
        by_class[k][1] += s["samples"]
        by_class[k][2] += mapped
        for i in range(0, len(s["cells"]), 2):
            c, m = s["cells"][i], s["cells"][i + 1]
            cell_cls[c] = max(cell_cls.get(c, 0), k)
            cell_samples[c] += m
        rows.append({"study_id": s["id"], "title": titles.get(s["id"], s.get("title", "")),
                     "bioprojects": " ".join(s["bioprojects"]), "doi": s.get("doi", ""),
                     "papers_mentioning": len(mentioning), "own_paper_found": int(bool(mentioning & own_ids)),
                     "later_papers": n, "samples": s["samples"], "samples_mapped": mapped})

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (-r["later_papers"], -r["samples"]))
    with (out / "reuse_by_study.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with (out / "reuse_classes.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["later_papers", "studies", "samples", "samples_mapped"])
        for k, (name, *_rest) in enumerate(CLASSES):
            w.writerow([name, *by_class[k]])

    # ---- figure: (a) map, (b) studies per class
    fig = plt.figure(figsize=(7.2, 4.6), facecolor=SURFACE)
    ax = fig.add_axes((0.01, 0.30, 0.98, 0.69))
    ax.set_xlim(-180, 180)
    ax.set_ylim(-80, 85)
    ax.set_aspect("equal")
    ax.axis("off")
    for ring in json.loads((Path(a.site_data) / "land.json").read_text()):
        ax.add_patch(Polygon(ring, closed=True, facecolor=LAND, edgecolor="none", zorder=1))
    cols, cell = grid["cols"], grid["cell"]
    for k in range(len(CLASSES)):  # low classes first, so reused cells sit on top
        xs, ys = [], []
        for c, kk in cell_cls.items():
            if kk == k:
                xs.append(-180 + (c % cols + 0.5) * cell)
                ys.append(-90 + (c // cols + 0.5) * cell)
        ax.scatter(xs, ys, s=4.5 if k == 0 else 9, marker="s", c=CLASSES[k][3], linewidths=0,
                   zorder=2 + k)
    ax.text(-178, 83, "a", fontsize=9, fontweight="bold", va="top", color=INK)
    fig.legend(handles=[Patch(facecolor=c, label=n) for n, _, _, c in CLASSES],
               title="Later papers that mention the study's BioProject", loc="lower left",
               bbox_to_anchor=(0.62, 0.06), frameon=False, fontsize=6.5, title_fontsize=6.5, ncol=2,
               handlelength=1.0, handleheight=1.0, alignment="left")

    bx = fig.add_axes((0.12, 0.08, 0.42, 0.18))
    names = [c[0] for c in CLASSES]
    vals = [by_class[k][0] for k in range(len(CLASSES))]
    bx.barh(range(len(names)), vals, color=[c[3] for c in CLASSES], height=0.72)
    bx.set_yticks(range(len(names)), names)
    bx.invert_yaxis()
    bx.set_xlabel("Studies with a BioProject", color=INK_2)
    for i, v in enumerate(vals):
        bx.text(v + max(vals) * 0.01, i, f"{v:,}", va="center", fontsize=6.5, color=INK_2)
    for sp in ("top", "right"):
        bx.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        bx.spines[sp].set_color(INK_3)
    bx.tick_params(colors=INK_2, length=2)
    bx.set_xlim(0, max(vals) * 1.15)
    bx.text(-0.2, 1.08, "b", transform=bx.transAxes, fontsize=9, fontweight="bold", color=INK)

    fig.savefig(out / "reuse.png", dpi=300, facecolor=SURFACE)  # PNG only (user, 2026-12-04)
    print(out / "reuse.png")
    for k, (name, *_r) in enumerate(CLASSES):
        print(f"{name:>10}: {by_class[k][0]:5,} studies, {by_class[k][1]:7,} samples ({by_class[k][2]:,} mapped)")
    print(f"own paper found among the mentions for {sum(r['own_paper_found'] for r in rows):,} studies")


if __name__ == "__main__":
    main()
