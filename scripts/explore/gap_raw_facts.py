#!/usr/bin/env python3
"""Mapping-gap check (explore.md A2b, 2026-11-30): for a handful of studies
whose paper we read by hand, dump what the pipeline actually extracted, so a
missing export value can be traced to (a) the paper text never reaching the
model, (b) the model not extracting it, or (c) extraction succeeding but
mapping / validation dropping it.

Read-only (immutable open: run only while nothing writes the database).

Writes OUT_DIR/:
  sources.csv          study_id, source_id, source_type, source_name, identifier, url, access
  raw_facts.csv        paper-side and method raw facts of the studies:
                       primer / control / instrument / platform / target /
                       marker / assay facts at any entity level, plus every
                       non-sample-level fact (sample-level rows would be
                       millions)
  standardized.csv     the studies' FAIRe standardized values for the same
                       fields, with the raw facts they cite

Usage: python scripts/explore/gap_raw_facts.py STUDIES_CSV [DB] [OUT_DIR]
"""
from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

studies_csv = Path(sys.argv[1])
db = sys.argv[2] if len(sys.argv) > 2 else "data/fair_ocean.db"
out = Path(sys.argv[3] if len(sys.argv) > 3 else "data/audits/gap_check")
out.mkdir(parents=True, exist_ok=True)
ids = [r["study_id"] for r in csv.DictReader(studies_csv.open())]
conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
marks = ",".join("?" * len(ids))
KEYS = ("primer", "cont", "blank", "instrument", "platform", "target", "marker", "gene", "assay", "region")
like = " or ".join(["lower(coalesce(f.fact_type_candidate,'') || ' ' || coalesce(f.raw_field_name,'')) like ?"] * len(KEYS))
like_args = [f"%{k}%" for k in KEYS]


def dump(name: str, sql: str, args: list) -> None:
    cur = conn.execute(sql, args)
    with open(out / name, "w", newline="") as h:
        w = csv.writer(h)
        w.writerow([d[0] for d in cur.description])
        n = 0
        for row in cur:
            w.writerow(row)
            n += 1
    print(f"{name}: {n:,} rows", flush=True)


dump("sources.csv",
     f"select study_id, source_id, source_type, source_name, external_identifier, url, access_status from sources where study_id in ({marks})", ids)
dump("raw_facts.csv",
     f"""select f.study_id, f.entity_level, f.fact_type_candidate, f.raw_field_name, f.raw_value,
                f.normalized_text_value, substr(f.evidence_quote, 1, 400) as evidence_quote,
                f.support_type, f.extraction_method, s.source_type, f.fact_id
         from raw_facts f left join sources s on s.source_id = f.source_id
         where f.study_id in ({marks})
           and (coalesce(f.entity_level, '') != 'sample' or ({like}))
         order by f.study_id, f.fact_type_candidate""", ids + like_args)
dump("standardized.csv",
     f"""select sv.study_id, sv.target_field, sv.standardized_value, e.fact_id
         from standardized_values sv
         left join standardized_value_evidence e on e.standardized_value_id = sv.standardized_value_id
         where sv.study_id in ({marks}) and sv.target_schema = 'faire'
           and (sv.target_field like 'pcr_primer%' or sv.target_field in
                ('neg_cont_0_1', 'pos_cont_0_1', 'instrument', 'platform', 'target_gene',
                 'target_subfragment', 'assay_type'))""", ids)
