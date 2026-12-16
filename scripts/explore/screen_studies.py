#!/usr/bin/env python3
"""Screen every study that will still cost time for non-marine content
(2026-12-16, explore.md A2r). Read-only (mode=ro&immutable=1): run on a
snapshot.

Targets (not merged, not already not_relevant), any of:
  - DISCOVER_IDENTIFIERS waiting (pending / retry_pending / claimed / running)
  - raw facts but no completed or waiting MAP_FAIRE (the mapping backlog)
  - a CNCB or MG-RAST identifier, or SAMC sample entities
  - 300 or more home sample entities
Per study: title, description (start), discovery trigger, home samples,
waiting task types, MAP_FAIRE status, and what its samples say: counts of
organism / host / isolation_source values classified with
scripts/marine_audit.categorize (medical, marine, freshwater, terrestrial,
engineered, other_host; ambiguous values not counted), plus CNCB sample
types from the fetched pages (--cncb-pages) for its SAMC samples.
Writes OUT/screen.csv (one row per study, largest first) and
OUT/values.csv (study, field, value, samples, category: top values).

Usage (login node is fine, or sbatch --wrap):
  python scripts/explore/screen_studies.py data/snapshots/fair_ocean_relink-2026-12-14.db \\
      data/audits/screen_2026-12-16 --cncb-pages data/cncb_biosample/pages.jsonl
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from marine_audit import categorize  # noqa: E402

FIELDS = ("organism", "host", "isolation_source", "host_species", "env_medium", "env_broad_scale")
CNCB_TYPE_CATEGORY = {
    "clinical or host-associated pathogen": "medical", "human sample": "medical",
    "environmental, food or other pathogen": "medical", "plant sample": "terrestrial",
    "model organism or animal sample": "other_host", "microbe": None, "virus sample": None,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("out")
    ap.add_argument("--cncb-pages")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"file:{a.db}?mode=ro&immutable=1", uri=True)
    t0 = time.time()
    skip = {s for (s,) in c.execute("select study_id from studies where canonical_status = 'merged' "
                                    "or marine_relevance_status = 'not_relevant'")}
    waiting = collections.defaultdict(collections.Counter)
    for sid, tt, n in c.execute("select study_id, task_type, count(*) from tasks where status in "
                                "('pending','retry_pending','claimed','running') group by 1, 2"):
        if sid:
            waiting[sid][tt] = n
    mapped = {s for (s,) in c.execute("select distinct study_id from tasks where task_type = 'MAP_FAIRE' "
                                      "and status = 'completed'")}
    special = {s for (s,) in c.execute("select distinct study_id from external_identifiers where identifier_type like 'cncb%' "
                                       "or identifier_type like 'mgrast%'")}
    special |= {s for (s,) in c.execute("select distinct study_id from entities where entity_level = 'sample' "
                                        "and external_identifier like 'SAMC%'")}
    home = dict(c.execute("select study_id, count(*) from entities where entity_level = 'sample' group by 1"))
    print(f"lookups done ({time.time() - t0:.0f}s)", flush=True)
    targets = set()
    for (sid,) in c.execute("select study_id from studies"):
        if sid in skip:
            continue
        w = waiting.get(sid, {})
        if (w.get("DISCOVER_IDENTIFIERS") or sid in special or home.get(sid, 0) >= 300
                or (sid not in mapped and not w.get("MAP_FAIRE"))):
            targets.add(sid)
    # the mapping-backlog test above also catches studies with no facts at all: keep only those with facts
    targets = {s for s in targets if s in special or home.get(s, 0) or waiting.get(s, {}).get("DISCOVER_IDENTIFIERS")
               or c.execute("select 1 from raw_facts where study_id = ? limit 1", (s,)).fetchone()}
    print(f"{len(targets):,} target studies ({time.time() - t0:.0f}s)", flush=True)

    cncb_type = {}
    if a.cncb_pages and Path(a.cncb_pages).exists():
        for line in open(a.cncb_pages):
            try:
                p = json.loads(line)
            except ValueError:
                continue
            if p.get("status") == 200 and p.get("sample_type"):
                cncb_type[p["accession"]] = p["sample_type"].strip().lower()

    rows, vrows = [], []
    for i, sid in enumerate(sorted(targets, key=lambda s: -home.get(s, 0)), 1):
        title, desc, trig, rel = c.execute("select coalesce(title,''), coalesce(description,''), coalesce(discovery_trigger,''), "
                                           "marine_relevance_status from studies where study_id = ?", (sid,)).fetchone()
        cats = collections.Counter()
        for ft, val, n in c.execute(
                "select fact_type_candidate, raw_value, count(distinct entity_id) from raw_facts where study_id = ? "
                f"and (fact_type_candidate || '') in ({','.join('?' * len(FIELDS))}) and entity_id is not null group by 1, 2",
                (sid, *FIELDS)):
            cat = categorize(val)
            if ft in ("organism", "host", "isolation_source") and cat:
                cats[(ft, cat)] += n
            vrows.append((sid, ft, (val or "")[:120], n, cat or ""))
        # one category per study from organism first, then host, then isolation source
        by = collections.Counter()
        for ft in ("organism", "host", "isolation_source"):
            part = {cat: n for (f, cat), n in cats.items() if f == ft}
            if part:
                by.update(part)
                break
        if cncb_type:
            for (acc,) in c.execute("select external_identifier from entities where study_id = ? and entity_level = 'sample' "
                                    "and external_identifier like 'SAMC%'", (sid,)):
                cat = CNCB_TYPE_CATEGORY.get(cncb_type.get(acc, ""), "")
                if cat:
                    by["cncb:" + cat] += 1
        total = sum(by.values())
        share = {k: round(v / total, 2) for k, v in by.most_common()} if total else {}
        marine = sum(v for k, v in by.items() if k.endswith(("marine", "freshwater")))
        w = waiting.get(sid, {})
        rows.append({
            "study_id": sid, "home_samples": home.get(sid, 0), "title": title[:160], "description": desc[:240].replace("\n", " "),
            "trigger": trig, "relevance": rel, "mapped": sid in mapped, "special": sid in special,
            "waiting": " ".join(f"{k}={v}" for k, v in w.items()),
            "classified_samples": total, "marine_or_fresh_share": round(marine / total, 2) if total else "",
            "categories": " ".join(f"{k}:{v}" for k, v in share.items()),
        })
        if i % 1000 == 0:
            print(f"  {i:,} / {len(targets):,} ({time.time() - t0:.0f}s)", flush=True)
    with (out / "screen.csv").open("w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    with (out / "values.csv").open("w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["study_id", "field", "value", "samples", "category"])
        top = collections.defaultdict(list)
        for r in vrows:
            top[(r[0], r[1])].append(r)
        for key, rs in top.items():
            wr.writerows(sorted(rs, key=lambda r: -r[3])[:8])
    print(f"done: {len(rows):,} studies -> {out} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
