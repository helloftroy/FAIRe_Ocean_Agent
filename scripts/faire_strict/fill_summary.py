#!/usr/bin/env python3
"""Per-term fill counts of the strict-FAIRe copy.

Each cell is classed as:
  value         a FAIRe-conforming value
  other         "other: ..." (present, but not in FAIRe's format/vocabulary)
  missing       a FAIRe missing-value term, or empty
  not_applicable  "not applicable[: ...]" (e.g. env_* for control samples)
A list cell counts as "value" if any item is a value, else "other" if any
item is other, else not_applicable / missing.

With ACCESS_CSV (scripts/faire_strict/study_access.py), each row also gets
the paper access of its study (best over linked studies: fulltext >
no_fulltext > no_publication), and missing cells are split by it:
missing_no_fulltext / missing_no_publication, plus rows_no_fulltext /
rows_no_publication.

With --with-data-only (2026-11-30): projectMetadata counts only the rows
of studies linked to at least one sample or library, so the study-level
denominator is the same population as the sample-level one. Leaves out
papers with no deposited data linked (2,262 of 7,102 studies in the
2026-11-30 export).

Sample kind (2026-12-15, explore.md A2m): when the strict copy has
x_sample_kind in extras_sampleMetadata.csv, missing sample cells are also
split by kind (missing_kind_<kind>, rows_kind_<kind>), so a figure can
show how much of a gap is isolates, tissues or samples with no source
metadata at all.

Usage: python scripts/faire_strict/fill_summary.py [--with-data-only] STRICT_DIR OUT_CSV [ACCESS_CSV]
"""
from __future__ import annotations

import collections
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checklist import TABLES, load_checklist  # noqa: E402

csv.field_size_limit(10**9)


def classify(value: str) -> str:
    if not value:
        return "missing"
    kinds = set()
    for item in (p.strip() for p in value.split("|")):
        if not item:
            continue
        low = item.lower()
        if low.startswith("other:"):
            kinds.add("other")
        elif low.startswith("not applicable"):
            kinds.add("not_applicable")
        elif low.startswith("missing"):
            kinds.add("missing")
        else:
            kinds.add("value")
    for k in ("value", "other", "not_applicable", "missing"):
        if k in kinds:
            return k
    return "missing"


_ACCESS_RANK = {"fulltext": 0, "no_fulltext": 1, "no_publication": 2}


def load_access(path: Path) -> dict[str, str]:
    with path.open(newline="") as handle:
        return {r["study_id"]: r["access"] for r in csv.DictReader(handle)}


def row_access(access: dict[str, str], study_ids: str) -> str:
    kinds = [access.get(s.strip(), "no_publication") for s in study_ids.split("|") if s.strip()]
    return min(kinds, key=_ACCESS_RANK.__getitem__) if kinds else "no_publication"


KINDS = ("environmental", "host-associated", "isolate or strain", "organism or tissue", "single-cell genome",
         "MAG or bin", "control", "no source metadata")


def load_kinds(src: Path) -> dict[str, str]:
    path = src / "extras_sampleMetadata.csv"
    if not path.exists():
        return {}
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        if "x_sample_kind" not in (reader.fieldnames or []):
            return {}
        return {r["samp_name"]: r["x_sample_kind"] for r in reader}


def studies_with_data(src: Path) -> set[str]:
    """Every study id linked to a sample or library row (home or shared)."""
    found: set[str] = set()
    for table in ("sampleMetadata", "experimentRunMetadata"):
        with (src / f"{table}.csv").open(newline="") as handle:
            reader = csv.reader(handle)
            sid = next(reader).index("internal_study_id")
            for row in reader:
                found.update(s.strip() for s in row[sid].split("|") if s.strip())
    return found


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--with-data-only"]
    src, out = Path(args[0]), Path(args[1])
    access = load_access(Path(args[2])) if len(args) > 2 else None
    keep = studies_with_data(src) if "--with-data-only" in sys.argv else None
    terms = load_checklist()
    kinds = load_kinds(src)
    rows = []
    for table in TABLES:
        with (src / f"{table}.csv").open(newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader)
            counts = [collections.Counter() for _ in header]
            n = 0
            by_access = collections.Counter()
            by_kind = collections.Counter()
            sid = header.index("internal_study_id")
            sname = header.index("samp_name") if table == "sampleMetadata" and kinds else None
            for row in reader:
                if keep is not None and table == "projectMetadata" and row[sid] not in keep:
                    continue
                n += 1
                acc = row_access(access, row[sid]) if access is not None else "fulltext"
                by_access[acc] += 1
                sample_kind = kinds.get(row[sname], "") if sname is not None else ""
                by_kind[sample_kind] += 1
                for i, v in enumerate(row):
                    kind = classify(v)
                    counts[i][kind] += 1
                    if kind == "missing" and acc != "fulltext":
                        counts[i]["missing_" + acc] += 1
                    if kind == "missing" and sample_kind:
                        counts[i]["missing_kind_" + sample_kind] += 1
        for col, c in zip(header, counts):
            if col not in terms:
                continue
            t = terms[col]
            rows.append({
                "table": table, "term": col, "section": t.section, "requirement": t.requirement,
                "rows": n, "value": c["value"], "other": c["other"],
                "not_applicable": c["not_applicable"], "missing": c["missing"],
                "pct_value": round(100 * c["value"] / n, 2),
                "pct_present": round(100 * (c["value"] + c["other"]) / n, 2),
                **({
                    "missing_no_fulltext": c["missing_no_fulltext"],
                    "missing_no_publication": c["missing_no_publication"],
                    "rows_no_fulltext": by_access["no_fulltext"],
                    "rows_no_publication": by_access["no_publication"],
                } if access is not None else {}),
                **({f"missing_kind_{k}": c["missing_kind_" + k] for k in KINDS} if kinds else {}),
                **({f"rows_kind_{k}": by_kind[k] for k in KINDS} if kinds else {}),
            })
        print(table, n, flush=True)
    with out.open("w", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
