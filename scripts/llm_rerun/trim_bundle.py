#!/usr/bin/env python3
"""Trim paper files that have no valid result yet, to save Codex tokens
(2026-12-01, explore.md A2e). Papers with a valid result are left alone so
their quotes keep matching.

Drops "### " sections whose title is about statistics, data availability,
supplements, acknowledgements, author info, phylogeny, taxonomic
descriptions, introduction/results/discussion/conclusion -- unless the
title also names sequencing, bioinformatics, sampling, DNA or PCR work.
Caps the abstract at MAX_ABSTRACT characters. Writes trim_log.csv.

Usage: python3 trim_bundle.py BUNDLE_DIR
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

DROP = re.compile(r"introduc|background|result|discuss|conclu|acknowledg|reference|literature cited|author|"
                  r"funding|competing|conflict|ethic|statistic|data availab|availability of|supplement|"
                  r"taxonomic description|description of|phylogen|abbreviation|declaration|consent|orcid|"
                  r"open access|copyright", re.I)
KEEP = re.compile(r"sequenc|bioinform|sampl|dna|rna|pcr|amplic|librar|extract|primer|filter|collect", re.I)
MAX_ABSTRACT = 1500


def trim(text: str) -> str:
    head, sep, body = text.partition("## Methods text")
    if not sep:
        return text
    pre, asep, abstract = head.partition("## Abstract")
    if asep:
        abstract = abstract.strip()
        if len(abstract) > MAX_ABSTRACT:
            abstract = abstract[:MAX_ABSTRACT] + " [...]"
        head = f"{pre}## Abstract\n\n{abstract}\n\n"
    parts = re.split(r"^(### .*)$", body, flags=re.M)
    out = [parts[0]]
    for title, chunk in zip(parts[1::2], parts[2::2]):
        if DROP.search(title) and not KEEP.search(title):
            continue
        out += [title, chunk]
    return head + sep + "".join(out)


def main() -> None:
    bundle = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(bundle))
    from validate_result import validate  # noqa: E402
    before = after = 0
    with open(bundle / "trim_log.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["paper_id", "chars_before", "chars_after"])
        for paper in sorted((bundle / "papers").glob("*.md")):
            result = bundle / "results" / f"{paper.stem}.json"
            if result.exists() and not validate(result):
                continue
            text = paper.read_text()
            new = trim(text)
            before += len(text)
            after += len(new)
            if new != text:
                paper.write_text(new)
                w.writerow([paper.stem, len(text), len(new)])
    print(f"untouched papers without a valid result: {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
