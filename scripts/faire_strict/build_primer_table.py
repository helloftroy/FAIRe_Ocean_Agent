#!/usr/bin/env python3
"""Primer name -> sequence table from our own corpus (2026-12-15,
explore.md A2m). Reads a strict export's projectMetadata.csv: every row
with exactly one forward (or reverse) primer name and exactly one valid
sequence is a vote for that name. Writes maps/primer_sequences.csv:

  name_key   normalised name (lower case; spaces, '-', '_', '.' and a
             trailing "primer" removed), so "515F", "515f" and "515 F" are
             one primer but "515F-Y" ("515fy") stays separate
  direction  forward | reverse
  sequence   the sequence most studies give (IUPAC, 5'->3')
  studies    studies that give this sequence
  total      studies that give any sequence for the name
  others     the other sequences with their study counts

correct_to_faire.py (R27) fills an empty pcr_primer_forward/_reverse from
this table only when studies >= 2 and studies / total >= 0.6; other rows
are kept for review.

Usage: python scripts/faire_strict/build_primer_table.py data/exports/<name>_strict
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(1 << 30)
OUT = Path(__file__).resolve().parent / "maps/primer_sequences.csv"
IUPAC = re.compile(r"^[ACGTURYSWKMBDHVNI]{14,40}$")


def name_key(name: str) -> str:
    key = name.strip().lower()
    key = re.sub(r"\bprimers?\b", "", key)
    return re.sub(r"[\s\-_.'’]", "", key)


def clean_sequence(seq: str) -> str | None:
    s = re.sub(r"^\s*5['’]?\s*[-–]?\s*", "", seq.strip())
    s = re.sub(r"\s*[-–]?\s*3['’]?\s*$", "", s)
    s = re.sub(r"[\s\-]", "", s).upper()
    return s if IUPAC.match(s) else None


def items(value: str) -> list[str]:
    return [p.strip() for p in (value or "").split("|") if p.strip() and not p.strip().lower().startswith(("missing", "not applicable", "other:"))]


def main() -> None:
    strict = Path(sys.argv[1])
    votes: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    shown: dict[tuple[str, str], Counter] = defaultdict(Counter)
    with (strict / "projectMetadata.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            for direction, name_col, seq_col in (("forward", "pcr_primer_name_forward", "pcr_primer_forward"),
                                                 ("reverse", "pcr_primer_name_reverse", "pcr_primer_reverse")):
                names, seqs = items(r.get(name_col, "")), items(r.get(seq_col, ""))
                if len(names) != 1 or len(seqs) != 1:
                    continue
                seq = clean_sequence(seqs[0])
                key = name_key(names[0])
                if not seq or len(key) < 2:
                    continue
                votes[(key, direction)][seq].add(r["internal_study_id"])
                shown[(key, direction)][names[0]] += 1
    rows = []
    for (key, direction), by_seq in votes.items():
        ranked = sorted(by_seq.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        total = len(set().union(*by_seq.values()))
        seq, studies = ranked[0]
        rows.append({
            "name_key": key, "direction": direction, "example_name": shown[(key, direction)].most_common(1)[0][0],
            "sequence": seq, "studies": len(studies), "total": total,
            "others": " | ".join(f"{s} ({len(st)})" for s, st in ranked[1:6]),
        })
    rows.sort(key=lambda r: (-r["total"], r["name_key"], r["direction"]))
    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    usable = sum(1 for r in rows if r["studies"] >= 2 and r["studies"] / r["total"] >= 0.6)
    print(f"{len(rows)} primer names ({usable} usable: >= 2 studies agree, >= 60%) -> {OUT}")


if __name__ == "__main__":
    main()
