#!/usr/bin/env python3
"""CNCB BioSample attributes for our SAMC samples (2026-12-15, explore.md A2m).

The 22,360 exported CNCB samples had no source attributes at all: the
seed crawler (seed_discovery/cncb_gsa_discovery.py) fetched each
BioSample page without asking for English, NGDC answered in Chinese, and
the English label aliases matched nothing. NGDC serves the English page
when the request carries Accept-Language: en.

Two steps, so the slow part never holds the database:

  fetch  (internet, no database writes; any node with internet, e.g. a
         service job beside discovery): lists every SAMC sample entity in
         a database copy (opened immutable) and fetches its English
         BioSample page, one request per second, appending one JSON line
         per sample to OUT (resumes: accessions already in OUT are
         skipped). Keeps sample type, organism, title, description and
         the attribute table. Never keeps the submitter, organization or
         dates of the page.
  load   (database writes: run as a db step inside a discovery job):
         reads OUT and writes the attributes as RawFacts on each SAMC
         sample entity, under its home study, with the attribute names
         NCBI BioSample uses (lat_lon, geo_loc_name, collection_date,
         env_biome, isolation_source, ...), so the existing mapping rules
         apply; names with no rule land in source_unmapped (tissue,
         strain, cncb_sample_type: the export's sample kind reads them).
         Idempotent: a sample that already has facts from this script is
         skipped. Writes the affected study ids for re-mapping. Dry run
         unless --apply.

Usage:
  python scripts/cncb_biosample_attributes.py fetch --db data/snapshots/fair_ocean_relink-2026-12-14.db \\
      --out data/cncb_biosample/pages.jsonl
  python scripts/cncb_biosample_attributes.py load --pages data/cncb_biosample/pages.jsonl \\
      --studies-out data/cncb_biosample/affected_studies.txt [--apply]
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

BASE = "https://ngdc.cncb.ac.cn/biosample/browse/"
HEADERS = {"User-Agent": "fair-ocean-agent cncb-biosample/1.0", "Accept-Language": "en-US,en"}
EXTRACTION_METHOD = "cncb_biosample_page"

# Page rows that are not sample attributes (the submitter row carries a
# person's email: never kept).
_SKIP = re.compile(r"^(accession|attributes|release date|bioproject accession|submitter|organization|submission date|"
                   r"resource name|related samples|samples?|gsa|gwh|gvm|cra\d+|'\+.*|.*\('\+count\+'\)|gsa \(\d+\)|title)$", re.I)
_ABSENT = re.compile(r"^(not applicable|not collected|not provided|missing.*|na|n/a|none|null|unknown|-+|\.)$", re.I)
# CNCB page label -> the attribute name NCBI BioSample uses (lower-case
# label keys). Anything else: the label in snake case.
LABEL_TO_FACT = {
    "sample name": "sample_name", "organism": "organism", "sample type": "cncb_sample_type", "description": "description",
    "collection date": "collection_date", "geographic location": "geo_loc_name", "latitude and longitude": "lat_lon",
    "environment biome": "env_biome", "environment feature": "env_feature", "environment material": "env_material",
    "broad-scale environmental context": "env_broad_scale", "local-scale environmental context": "env_local_scale",
    "environmental medium": "env_medium", "isolation source": "isolation_source", "depth": "depth", "elevation": "elev",
    "altitude": "altitude", "temperature": "temp", "salinity": "salinity", "ph": "ph", "host": "host", "tissue": "tissue",
    "strain": "strain", "isolate": "isolate", "culture collection": "culture_collection", "sex": "sex", "age": "age",
    "development stage": "dev_stage", "cultivar": "cultivar", "breed": "breed", "ecotype": "ecotype",
    "biomaterial provider": "biomaterial_provider", "collected by": "collected_by", "host disease": "host_disease",
}


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_page(raw: str) -> dict:
    """{"sample_type", "organism", "title", "description", "attributes": {label: value}}"""
    rows: list[tuple[str, str]] = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", raw, re.I | re.S):
        cells = [_text(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.I | re.S)]
        if len(cells) >= 2 and cells[-2] and cells[-1]:
            rows.append((cells[-2].rstrip(":").strip(), cells[-1]))
    out: dict = {"attributes": {}}
    for label, value in rows:
        low = label.lower()
        if low in ("sample type", "organism", "title", "description"):
            out[low.replace(" ", "_")] = value
        if _SKIP.match(low) or "@" in value or _ABSENT.match(value):
            continue
        out["attributes"].setdefault(label, value[:2000])
    return out


def cmd_fetch(args) -> None:
    import httpx

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        for line in out.open():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            # only a page that came back is done; 429/503/errors are fetched again
            if rec.get("status") == 200:
                done.add(rec["accession"])
    c = sqlite3.connect(f"file:{args.db}?mode=ro&immutable=1", uri=True)
    todo = [a for (a,) in c.execute("select distinct external_identifier from entities where entity_level = 'sample' "
                                    "and external_identifier like 'SAMC%' order by 1") if a not in done]
    print(f"{len(done):,} already fetched, {len(todo):,} to fetch", flush=True)
    client = httpx.Client(timeout=60, follow_redirects=True, headers=HEADERS)
    with out.open("a") as fh:
        for i, acc in enumerate(todo, 1):
            rec = {"accession": acc}
            for attempt in range(6):
                try:
                    r = client.get(BASE + acc)
                    rec["status"] = r.status_code
                    if r.status_code in (429, 500, 502, 503, 504):
                        # rate limit or server busy: wait (Retry-After if given) and try again
                        wait = r.headers.get("Retry-After", "")
                        time.sleep(int(wait) if wait.isdigit() else 30 * (attempt + 1))
                        continue
                    if r.status_code == 200:
                        parsed = parse_page(r.text)
                        if "sample_type" not in parsed and "样本" in r.text:
                            rec["status"] = "chinese_page"
                            time.sleep(5)
                            continue
                        rec.update(parsed)
                    break
                except httpx.HTTPError as exc:
                    rec["status"] = f"error: {type(exc).__name__}"
                    time.sleep(10 * (attempt + 1))
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if i % 500 == 0:
                fh.flush()
                print(f"  {i:,} / {len(todo):,}", flush=True)
            time.sleep(args.interval)
    print("fetch done", flush=True)


def fact_name(label: str) -> str:
    low = label.strip().lower()
    return LABEL_TO_FACT.get(low, re.sub(r"[^a-z0-9]+", "_", low).strip("_"))


def cmd_load(args) -> None:
    from sqlalchemy import select

    from fair_ocean_agent.database.enums import EntityLevel, ReviewStatus, SupportType
    from fair_ocean_agent.database.models import Entity, RawFact
    from fair_ocean_agent.database.session import session_scope

    pages = [json.loads(line) for line in open(args.pages)]
    ok = [p for p in pages if p.get("status") == 200 and (p.get("attributes") or p.get("sample_type"))]
    print(f"{len(pages):,} pages, {len(ok):,} with attributes", flush=True)
    studies: set[str] = set()
    counts = {"samples": 0, "facts": 0, "no_entity": 0, "already_loaded": 0}
    with session_scope() as session:
        for i, p in enumerate(ok, 1):
            ent = session.scalars(select(Entity).where(Entity.entity_level == EntityLevel.SAMPLE.value,
                                                       Entity.external_identifier == p["accession"])).first()
            if ent is None:
                counts["no_entity"] += 1
                continue
            if session.scalars(select(RawFact.fact_id).where(RawFact.entity_id == ent.entity_id,
                                                             RawFact.extraction_method == EXTRACTION_METHOD).limit(1)).first():
                counts["already_loaded"] += 1
                studies.add(ent.study_id)  # a re-run still re-maps them
                continue
            attrs = dict(p.get("attributes") or {})
            for key in ("sample_type", "organism", "description"):
                if p.get(key) and not _ABSENT.match(p[key]):
                    attrs.setdefault({"sample_type": "Sample type", "organism": "Organism", "description": "Description"}[key], p[key])
            for label, value in attrs.items():
                if not value or _ABSENT.match(value):
                    continue
                name = fact_name(label)
                if args.apply:
                    session.add(RawFact(
                        study_id=ent.study_id, entity_id=ent.entity_id, entity_level=EntityLevel.SAMPLE.value,
                        fact_type_candidate=name, raw_field_name=label, raw_value=value,
                        source_locator=f"cncb_biosample.{p['accession']}.{label}",
                        support_type=SupportType.STRUCTURED_SOURCE.value, extraction_method=EXTRACTION_METHOD,
                        review_status=ReviewStatus.ACCEPTED.value,
                    ))
                counts["facts"] += 1
            counts["samples"] += 1
            studies.add(ent.study_id)
            if args.apply and i % 2000 == 0:
                session.flush()
        if not args.apply:
            session.rollback()
    Path(args.studies_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.studies_out).write_text("".join(f"{s}\n" for s in sorted(studies)))
    print(("applied: " if args.apply else "dry run: ") + json.dumps(counts) + f", {len(studies):,} studies -> {args.studies_out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--db", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--interval", type=float, default=1.0)
    lo = sub.add_parser("load")
    lo.add_argument("--pages", required=True)
    lo.add_argument("--studies-out", required=True)
    lo.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    {"fetch": cmd_fetch, "load": cmd_load}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
