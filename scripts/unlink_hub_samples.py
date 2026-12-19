#!/usr/bin/env python3
"""Unlink samples from hub studies that hold other studies' samples
(2026-12-19, explore.md A2s/A2t).

Input: a hand-reviewed CSV (hub_study, samp_name, owner_studies,
sample_projects, reason), e.g. curation/hub_unlinks_2026-12-19.csv: per
hub, the samples that the study owning the sample's project also holds.
For each row, in the database:
  - skip if the sample is linked to no other study we keep (it would be
    left without a study: never orphan a sample here);
  - skip if the hub's paper text names the sample or one of its projects
    (external_identifiers with a paper-text source, as relink_samples.py
    counts citers): that is a reanalysis link and stays;
  - otherwise remove the hub link with relink_samples.apply_plan (runs,
    facts and relationships go with it; a sample whose home was the hub is
    re-homed to an owner, else to another kept study; curation_exclusions
    records "unlinked"/"rehomed" so discovery does not link it back).
Dry run unless --apply (writes OUT/plan.csv and OUT/skipped.csv either way).

Usage: python scripts/unlink_hub_samples.py --db DB --links CSV --out DIR [--apply] [--run-label L]
"""
from __future__ import annotations

import argparse
import collections
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from relink_samples import PAPER_SOURCE, apply_plan, chunks, qmarks  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--links", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--run-label", default="hub-unlinks-2026-12-19")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    uri = f"file:{a.db}" + ("" if a.apply else "?mode=ro&immutable=1")
    conn = sqlite3.connect(uri, uri=True)
    rows = list(csv.DictReader(open(a.links, newline="")))
    hubs = sorted({r["hub_study"] for r in rows})
    accs = sorted({r["samp_name"] for r in rows})

    gone = {s for (s,) in conn.execute("select study_id from studies where marine_relevance_status = 'not_relevant' "
                                       "or canonical_status = 'merged'")}
    # identifiers each hub's paper text names
    cited = collections.defaultdict(set)
    for ch in chunks(hubs):
        for sid, val, src in conn.execute(f"select study_id, identifier_value, coalesce(source,'') from external_identifiers "
                                          f"where study_id in ({qmarks(ch)})", ch):
            if PAPER_SOURCE.search(src):
                cited[sid].add(val)
    ents = collections.defaultdict(list)  # accession -> [(entity, home)]
    for ch in chunks(accs):
        for eid, home, acc in conn.execute(f"select entity_id, study_id, external_identifier from entities "
                                           f"where entity_level = 'sample' and external_identifier in ({qmarks(ch)})", ch):
            ents[acc].append((eid, home))
    links = collections.defaultdict(set)
    for ch in chunks([e for v in ents.values() for e, _ in v]):
        for eid, sid in conn.execute(f"select entity_id, study_id from entity_studies where entity_id in ({qmarks(ch)})", ch):
            links[eid].add(sid)

    plan, skipped = [], []
    for r in rows:
        hub, acc = r["hub_study"], r["samp_name"]
        projects = set(filter(None, r["sample_projects"].split("|")))
        owners = [o for o in r["owner_studies"].split("|") if o]
        if acc in cited[hub] or projects & cited[hub]:
            skipped.append({**r, "why": "hub paper text names it"})
            continue
        found = False
        for eid, home in ents.get(acc, []):
            if hub not in links[eid] and home != hub:
                continue
            found = True
            kept = sorted(links[eid] - {hub} - gone)
            if not kept:
                skipped.append({**r, "why": "no other kept study"})
                continue
            to = home if home in kept else next((o for o in owners if o in kept), kept[0])
            plan.append({"accession": acc, "entity_id": eid, "kind": "hub_unlink", "from_home": home, "to_home": to,
                         "remove": hub, "keep": " ".join(kept), "project": r["sample_projects"]})
        if not found:
            skipped.append({**r, "why": "not linked to the hub any more"})

    why = collections.Counter(s["why"] for s in skipped)
    per = collections.Counter(p["remove"] for p in plan)
    rehome = sum(1 for p in plan if p["to_home"] != p["from_home"])
    print(f"{len(rows):,} reviewed links in {len(hubs)} hubs: {len(plan):,} to unlink ({rehome:,} re-homed); "
          f"skipped {dict(why)}", flush=True)
    for h, n in per.most_common():
        print(f"  {n:6,} {h}")
    with (out / "plan.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["accession", "entity_id", "kind", "from_home", "to_home", "remove", "keep", "project"])
        w.writeheader()
        w.writerows(plan)
    with (out / "skipped.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[*rows[0].keys(), "why"] if rows else ["why"])
        w.writeheader()
        w.writerows(skipped)
    if not a.apply:
        print(f"dry run: nothing written; plan in {out}")
        return
    if plan:
        apply_plan(conn, plan, [], a.run_label)
    conn.commit()
    print(f"applied: {len(plan):,} hub links removed")


if __name__ == "__main__":
    main()
