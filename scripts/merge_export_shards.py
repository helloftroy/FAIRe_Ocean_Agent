#!/usr/bin/env python3
"""Join the per-shard FAIRe exports (export-faire --shard I/N) into one
export folder (2026-11-28).

Each table that is built per study (projectMetadata, sampleMetadata,
experimentRunMetadata) is concatenated from SHARD_ROOT/shard_*/; every
shard must have the same header. Shards split by study and a sample row
is only ever written under its home study, so no row appears twice (the
script checks samp_name in sampleMetadata). Refuses to run if any shard
is missing a table.

Usage: python scripts/merge_export_shards.py SHARD_ROOT N OUT_DIR
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

TABLES = ("projectMetadata", "sampleMetadata", "experimentRunMetadata")


def main() -> None:
    root, n, out = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    csv.field_size_limit(sys.maxsize)
    shards = [root / f"shard_{i}" for i in range(n)]
    missing = [str(s / f"{t}.csv") for s in shards for t in TABLES if not (s / f"{t}.csv").exists()]
    if missing:
        sys.exit("missing shard output (re-run those shards):\n  " + "\n  ".join(missing))
    for table in TABLES:
        header = None
        rows = 0
        seen: set[str] = set()
        dups = 0
        with open(out / f"{table}.csv", "w", newline="") as h:
            w = csv.writer(h)
            for s in shards:
                with open(s / f"{table}.csv", newline="") as f:
                    r = csv.reader(f)
                    head = next(r)
                    if header is None:
                        header = head
                        w.writerow(header)
                        key = header.index("samp_name") if table == "sampleMetadata" and "samp_name" in header else None
                    elif head != header:
                        sys.exit(f"{s / table}.csv: header differs from shard_0")
                    for row in r:
                        if key is not None:
                            if row[key] in seen:
                                dups += 1
                            seen.add(row[key])
                        w.writerow(row)
                        rows += 1
        print(f"{table}: {rows:,} rows from {n} shards" + (f" ({dups:,} repeated samp_name!)" if dups else ""))


if __name__ == "__main__":
    main()
