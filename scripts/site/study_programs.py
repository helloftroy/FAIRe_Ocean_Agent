#!/usr/bin/env python3
"""Tag each exported study with the sampling program(s), expeditions or
cruises it belongs to (2026-12-12, PI request for the website).

FAIRe v1.0.2 has no program or expedition column (only the NOAA variant
adds expedition_id / expeditionName), so this is derived:

1. Marine Microbial Observatories catalogue
   (reference/microbial_observatories/): a study is tagged when one of
   its samples (samp_name or materialSampleID) is a catalogue sample
   accession, or one of its project_ids is a catalogue data accession.
2. Program names written out in the study title, the study summary
   (study_factor) or the expedition text extracted from papers and
   BioSamples (extras_sampleMetadata internal_expedition_id). The
   patterns are hand-written and kept narrow: full names, or acronyms
   only where they cannot be an ordinary word (HOT only as "HOT-2xx",
   AMT only with a cruise number, and so on). Place names alone
   (Kongsfjorden, Bedford Basin) do not count.

Also keeps up to three short expedition / cruise texts per study, as
reported (cruise IDs such as "SR2111", "PS99"), for the study details.

Writes data/audits/study_programs.csv: study_id, programs (" | "),
evidence (" | ", one per program: catalogue_samples:N,
catalogue_project, or text:<field>), cruise_text.

Usage: python scripts/site/study_programs.py STRICT_DIR [--titles CSV] [--out CSV]
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "reference/microbial_observatories/catalogue_d101525.json"
csv.field_size_limit(10**9)

# Catalogue record id -> short display label (default: the record name).
LABELS = {
    "tara": "Tara Oceans / Tara Pacific",
    "malaspina": "Malaspina 2010",
    "gos": "Global Ocean Sampling (GOS)",
    "osd": "Ocean Sampling Day (OSD)",
    "bio-go-ship": "Bio-GO-SHIP",
    "biogeotraces": "bioGEOTRACES",
}

# (label, pattern). Case-sensitive unless the pattern starts with (?i).
PATTERNS = [
    ("Tara Oceans / Tara Pacific", r"(?i)\bTara[ _-]?(Oceans?|Pacific|Polar|Arctic|Mediterran\w*|Microbiomes?|expedition|Europa)\b"),
    ("Malaspina 2010", r"(?i)\bMalaspina\b"),
    ("Global Ocean Sampling (GOS)", r"(?i)Global Ocean Sampling"),
    ("Ocean Sampling Day (OSD)", r"(?i)Ocean Sampling Day"),
    ("bioGEOTRACES", r"(?i)\b(bio)?GEOTRACES\b"),
    ("Bio-GO-SHIP", r"(?i)\bBio[- ]?GO[- ]?SHIP\b|\bGO-SHIP\b"),
    ("Atlantic Meridional Transect", r"(?i)Atlantic Meridional Transect|\bAMT[- ]?\d{1,2}\b"),
    ("Antarctic Circumnavigation Expedition", r"(?i)Antarctic Circumnavigation Expedition"),
    ("MOSAiC", r"\bMOSAiC\b|\bMOSAIC (expedition|drift)|(?i:Multidisciplinary drifting Observatory)"),
    ("NAAMES", r"\bNAAMES\b"),
    ("EXPORTS", r"\bEXPORTS\b"),
    ("Nansen Legacy", r"(?i)Nansen Legacy"),
    ("West Coast Ocean Acidification Cruise", r"(?i)West Coast Ocean Acidification|\bWCOA\b"),
    ("IODP / ODP ocean drilling", r"\bIODP\b|(?i:Integrated Ocean Drilling|International Ocean Discovery Program|Ocean Drilling Program)"),
    ("Polarstern cruises", r"(?i)\bPolarstern\b"),
    ("EMO BON", r"\bEMO ?BON\b|(?i:European Marine Omics)"),
    ("Australian Microbiome / IMOS", r"(?i)Australian Microbiome|Australian Marine Microbial Biodiversity|\bIMOS\b|Integrated Marine Observing System"),
    ("Earth Microbiome Project", r"(?i)Earth Microbiome Project"),
    ("Census of Marine Life (ICoMM)", r"\bICoMM\b|(?i:International Census of Marine Microbes|Census of Marine Life)"),
    ("Bermuda Atlantic Time Series", r"\bBATS\b|(?i:Bermuda Atlantic Time[- ]?Series)"),
    ("Hawaii Ocean Time series", r"(?i)Hawai.?i Ocean Time[- ]?series|Station ALOHA|\bHOT[- ]?\d{3}\b"),
    ("CalCOFI", r"(?i)CalCOFI|California Cooperative Oceanic"),
    ("San Pedro Ocean Time Series", r"\bSPOT\b|(?i:San Pedro Ocean Time)"),
    ("CARIACO Ocean Time-Series", r"(?i)\bCARIACO\b"),
    ("LINE P", r"\bLine P\b|\bLINE P\b"),
    ("Saanich Inlet Time-Series", r"(?i)Saanich Inlet"),
    ("LTER Hausgarten", r"(?i)\bHAUSGARTEN\b"),
    ("FRAM Molecular Observatory", r"(?i)FRAM (Molecular )?Observatory"),
    ("Helgoland Roads", r"(?i)Helgoland Roads"),
    ("Blanes Bay Microbial Observatory", r"(?i)Blanes Bay"),
    ("Western Channel Observatory (L4)", r"(?i)Western Channel Observatory|\bstation L4\b|\bL4 station\b"),
    ("Palmer LTER", r"(?i)Palmer (LTER|Long[- ]Term)"),
    ("Martha's Vineyard Coastal Observatory", r"(?i)Martha.?s Vineyard Coastal Observatory|\bMVCO\b"),
    ("Monterey Bay Time Series", r"(?i)Monterey Bay Time[- ]?Series|Monterey Bay (station )?M[012]\b"),
    ("Narragansett Bay Long-Term Plankton Time Series", r"(?i)Narragansett Bay Long[- ]Term"),
    ("Linnaeus Microbial Observatory", r"(?i)Linnaeus Microbial Observatory"),
    ("Boknis Eck", r"(?i)Boknis Eck"),
    ("Arctic MBON", r"\bAMBON\b|(?i:Arctic Marine Biodiversity Observ)"),
    ("MBON (Marine Biodiversity Observation Network)", r"\bMBON\b|(?i:Marine Biodiversity Observation Network)"),
    ("LTER (Long Term Ecological Research)", r"\bLTER\b|(?i:Long[- ]Term Ecological Research)"),
    ("Southern Ocean Time Series", r"(?i)Southern Ocean Time[- ]?Series"),
    ("EcoFOCI", r"\bEcoFOCI\b"),
    ("CALeDNA", r"\bCALeDNA\b"),
]
COMPILED = [(label, re.compile(p)) for label, p in PATTERNS]
SHORT_CRUISE = 80  # longer expedition texts are sentences from papers, not names
# A short text counts as a cruise name when it says cruise / expedition /
# voyage ... or is an ID such as HOT156, EX2201, SR2111, PS122, AB02.
CRUISE_LIKE = re.compile(
    r"(?i)\b(cruise|expedition|voyage|campaign|survey|leg|R/?V|ship)\b|^[A-Z]{1,5}[-_ ]?\d{2,4}[A-Z]?(\b|$)")
JUNK = re.compile(r"(?i)\bstation\b|fmicb|time:|figure|\btable\b|^\d")


def split_ids(v: str) -> list[str]:
    return [x for x in (v or "").split("|") if x]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("strict")
    ap.add_argument("--titles", default=str(ROOT / "data/audits/study_titles.csv"))
    ap.add_argument("--out", default=str(ROOT / "data/audits/study_programs.csv"))
    a = ap.parse_args()
    strict = Path(a.strict)

    cat = json.loads(CATALOGUE.read_text())
    sample_prog, project_prog = {}, {}
    for recs in cat["records"].values():
        for e in recs:
            label = LABELS.get(e["id"], e["name"])
            for s in e["samples"]:
                sample_prog.setdefault(s, label)
            for p in e["data-accessions"]:
                project_prog.setdefault(p, label)

    texts = collections.defaultdict(list)  # study -> [(field, text)]
    evidence = collections.defaultdict(dict)  # study -> {label: evidence}
    cat_samples = collections.defaultdict(collections.Counter)
    studies = []
    for r in csv.DictReader(open(strict / "projectMetadata.csv", newline="")):
        for s in split_ids(r["internal_study_id"]):
            if s not in evidence:
                studies.append(s)
                evidence[s]
            for p in re.split(r"\s*\|\s*", r.get("project_id") or ""):
                if p in project_prog:
                    evidence[s].setdefault(project_prog[p], "catalogue_project")
            if r.get("study_factor"):
                texts[s].append(("summary", r["study_factor"]))
    exported = set(evidence)
    if Path(a.titles).exists():
        for r in csv.DictReader(open(a.titles, newline="")):
            if r["study_id"] in exported and r.get("title"):
                texts[r["study_id"]].append(("title", r["title"]))

    for r in csv.DictReader(open(strict / "sampleMetadata.csv", newline="")):
        hit = sample_prog.get(r["samp_name"]) or sample_prog.get(r.get("materialSampleID") or "")
        if hit:
            for s in split_ids(r["internal_study_id"]):
                if s in exported:
                    cat_samples[s][hit] += 1

    cruise = collections.defaultdict(collections.Counter)
    seen_exp = collections.defaultdict(set)
    for r in csv.DictReader(open(strict / "extras_sampleMetadata.csv", newline="")):
        v = (r.get("internal_expedition_id") or "").strip()
        if not v or v.startswith(("missing", "not applicable")):
            continue
        # Only the sample's home study (first exported one listed): a
        # shared sample's text otherwise tagged every study that reuses it
        # (found: a forest soil study tagged IODP).
        home = next((x for x in split_ids(r["internal_study_id"]) if x in exported), None)
        if home is None:
            continue
        for part in re.split(r"\s*\|\s*", v):
            if part and len(part) <= SHORT_CRUISE and CRUISE_LIKE.search(part) and not JUNK.search(part):
                cruise[home][part] += 1
        if v not in seen_exp[home]:
            seen_exp[home].add(v)
            texts[home].append(("expedition", v))

    for s, c in cat_samples.items():
        for label, n in c.items():
            evidence[s][label] = f"catalogue_samples:{n}"
    for s, items in texts.items():
        for field, text in items:
            for label, rx in COMPILED:
                if label not in evidence[s] and rx.search(text):
                    evidence[s][label] = f"text:{field}"

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    per_label = collections.Counter()
    with out.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["study_id", "programs", "evidence", "cruise_text"])
        for s in studies:
            ev = evidence[s]
            per_label.update(list(ev))
            w.writerow([s, " | ".join(ev), " | ".join(ev.values()),
                        " | ".join(t for t, _ in cruise[s].most_common(3))])
    tagged = sum(1 for s in studies if evidence[s])
    print(f"{len(studies):,} studies; {tagged:,} with a program; "
          f"{sum(1 for s in studies if cruise[s]):,} with a short cruise text")
    for label, n in per_label.most_common():
        print(f"  {n:5d}  {label}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
