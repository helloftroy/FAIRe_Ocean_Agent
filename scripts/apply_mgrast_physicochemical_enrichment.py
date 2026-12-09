#!/usr/bin/env python3
"""Backfills physicochemical/environmental facts (and the sample entities
themselves) from MG-RAST's own per-sample scrape (mgrast_samples, populated
by mgrast_discovery.py's metadata phase) onto the main pipeline database --
same idea, same reasoning, and the same shape as
apply_cncb_physicochemical_enrichment.py: MG-RAST's own discovery pipeline
already scraped rich per-sample data into its own local database, so a
backfill from that local database is more efficient than a live adapter
re-fetching the same data from MG-RAST's API, and no MG-RAST source
adapter exists in workflow/handlers.py's _REPOSITORY_ADAPTER_CLASSES to do
that live fetch anyway.

Unlike CNCB (whose native study identifier -- CRA -- is one level removed
from the project accession the samples are actually keyed by, requiring a
cra_accessions_json indirection), an MG-RAST study's own
IdentifierType.MGRAST_PROJECT_ID value IS the exact key mgrast_samples.
mgrast_project_id is keyed by -- no indirection needed.

For each Study with an MGRAST_PROJECT_ID identifier, get-or-creates one
real SAMPLE Entity per mgrast_samples row for that project (via
identity/entity_linking.py's get_or_create_entity, the same established,
idempotent, cross-study-safe choke point used throughout this pipeline),
preferring the sample's own real BioSample accession as the external
identifier when MG-RAST's own metadata included a valid one (so a sample
independently discovered via NCBI/ENA later merges into the same Entity
rather than duplicating it) and falling back to a namespaced
"mgrast:<mgrast_sample_id>" identifier otherwise -- MG-RAST's own sample
ID is only unique per-project (mgrast_samples' own primary key is
(mgrast_project_id, mgrast_sample_id)), so it needs the namespace prefix
to be safe as a global external_identifier, unlike CNCB's SAMC accessions
which are already globally unique on their own.

Writes RawFact rows (support_type=structured_source) using the same
fact_type_candidate names apply_gold_physicochemical_enrichment.py and
apply_cncb_physicochemical_enrichment.py already write (temp/salinity/ph/
diss_oxygen/chlorophyll/depth/latitude/longitude/collection_date/
env_broad_scale/env_local_scale/env_medium/size_frac) -- no new mapping
rules needed.

Deliberately out of scope, matching the CNCB script's own precedent:
MG-RAST's own nitrate/nitrite/ammonium/phosphate columns have no existing
MappingRule and aren't backfilled here; nor is mgrast_datasets' own
sequencing/library metadata (platform, primers, target gene) -- this
script is physicochemical/sample-level only.

Idempotent and dry-run by default, same as the GOLD/CNCB scripts. Reports
which touched studies already completed MAP_FAIRE.

2026-12-09 additions (explore.md A2f, the one-pass MG-RAST step):
--projects CSV limits the run to the projects in that file's
mgrast_project column (curation/mgrast_keep_2026-12-04.csv, the 101
hand-reviewed marine/freshwater projects); --runs also adds one
experiment_run entity per mgrast_datasets row of those projects, linked to
its sample (lib_id / seq_run_id = the MG-RAST dataset id, or its INSDC run
accession when MG-RAST lists one, filename, checksum, download URL as
associatedSequences, platform, instrument) plus the dataset's target_gene
on the sample; --enqueue-discovery queues DISCOVER_IDENTIFIERS for the
studies that have a DOI or PMID, so their papers are fetched by the next
discovery job. The MG-RAST database is opened read-only (immutable).

Usage:
    python -m fair_ocean_agent.cli ingest-seeds cluster/seeds_mgrast_2026-12-04.csv
    python scripts/apply_mgrast_physicochemical_enrichment.py --projects curation/mgrast_keep_2026-12-04.csv --runs --enqueue-discovery
    python scripts/apply_mgrast_physicochemical_enrichment.py --projects curation/mgrast_keep_2026-12-04.csv --runs --enqueue-discovery --apply
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from pathlib import Path

from sqlalchemy import select

from fair_ocean_agent.database.enums import (
    EntityLevel,
    EntityRelationshipType,
    IdentifierType,
    SupportType,
    TaskStatus,
    TaskType,
)
from fair_ocean_agent.database.models import Entity, ExternalIdentifier, RawFact, Task
from fair_ocean_agent.database.session import session_scope
from fair_ocean_agent.identity.entity_linking import get_or_create_entity, get_or_create_entity_relationship
from fair_ocean_agent.seed_discovery.mgrast_discovery import BIOSAMPLE_RE, SRA_RUN_RE
from fair_ocean_agent.workflow.task_queue import enqueue_task

SOURCE_LOCATOR = "mgrast_enrichment"

# (mgrast_samples column, fact_type_candidate expected by an existing
# mapping/rules.py MappingRule at EntityLevel.SAMPLE) -- same fact_type
# names the GOLD/CNCB enrichment scripts already write.
MGRAST_FIELD_TO_FACT_TYPE = (
    ("latitude", "latitude"),
    ("longitude", "longitude"),
    ("collection_date", "collection_date"),
    ("depth", "depth"),
    ("env_broad_scale", "env_broad_scale"),
    ("env_local_scale", "env_local_scale"),
    ("env_medium", "env_medium"),
    ("size_fraction", "size_frac"),
    ("temperature", "temp"),
    ("salinity", "salinity"),
    ("ph", "ph"),
    ("dissolved_oxygen", "diss_oxygen"),
    ("oxygen", "diss_oxygen"),
    ("chlorophyll", "chlorophyll"),
)


def _connect_read_only(mgrast_db_path: Path) -> sqlite3.Connection:
    # immutable=1: plain mode=ro fails with "locking protocol" on the
    # cluster's Lustre mount.
    return sqlite3.connect(f"file:{mgrast_db_path}?mode=ro&immutable=1", uri=True)


def _mgrast_samples_by_project(mgrast_db_path: Path) -> dict[str, list[sqlite3.Row]]:
    conn = _connect_read_only(mgrast_db_path)
    conn.row_factory = sqlite3.Row
    samples_by_project: dict[str, list[sqlite3.Row]] = {}
    for row in conn.execute("SELECT * FROM mgrast_samples WHERE mgrast_sample_id IS NOT NULL AND mgrast_sample_id != ''"):
        samples_by_project.setdefault(row["mgrast_project_id"], []).append(row)
    conn.close()
    return samples_by_project


def _mgrast_datasets_by_project(mgrast_db_path: Path) -> dict[str, list[sqlite3.Row]]:
    conn = _connect_read_only(mgrast_db_path)
    conn.row_factory = sqlite3.Row
    by_project: dict[str, list[sqlite3.Row]] = {}
    for row in conn.execute("SELECT * FROM mgrast_datasets"):
        by_project.setdefault(row["mgrast_project_id"], []).append(row)
    conn.close()
    return by_project


def read_project_list(path: Path) -> set[str]:
    with open(path, newline="") as fh:
        return {r["mgrast_project"].strip() for r in csv.DictReader(fh) if (r.get("mgrast_project") or "").strip()}


_MGM_ID_RE = re.compile(r"^(?:mgm)?(\d+\.\d+)$", re.IGNORECASE)


def _dataset_run_identifier(dataset: sqlite3.Row) -> str:
    """The INSDC run accession when MG-RAST lists exactly one (so a run
    also found through ENA merges into the same entity), else the MG-RAST
    dataset id under an mgrast: namespace."""
    try:
        runs = [r.strip().upper() for r in json.loads(dataset["run_accessions_json"] or "[]")]
    except (TypeError, ValueError):
        runs = []
    runs = [r for r in runs if SRA_RUN_RE.fullmatch(r)]
    if len(runs) == 1:
        return runs[0]
    return f"mgrast:{dataset['mgrast_dataset_id']}"


def _dataset_download_url(dataset: sqlite3.Row) -> str | None:
    locator = (dataset["download_locator"] or "").strip()
    if locator.startswith("https://"):
        return locator
    m = _MGM_ID_RE.match((dataset["mgrast_dataset_id"] or "").strip())
    if m and dataset["raw_sequence_available"]:
        return f"https://api.mg-rast.org/download/mgm{m.group(1)}?file=050.1"
    return None


def _run_facts(dataset: sqlite3.Row, run_identifier: str) -> list[tuple[str, str, str]]:
    """(fact_type_candidate, raw_field_name, value) for one dataset row,
    using fact types that already have experiment_run MappingRules."""
    dataset_id = (dataset["mgrast_dataset_id"] or "").strip()
    run_id = run_identifier if not run_identifier.startswith("mgrast:") else dataset_id
    facts = [
        ("lib_id", "mgrast_dataset_id", dataset_id),
        ("seq_run_id", "mgrast_dataset_id" if run_id == dataset_id else "run_accessions_json", run_id),
        ("filename", "input_filename", dataset["input_filename"]),
        ("checksum_filename", "checksum", dataset["checksum"]),
        ("associatedSequences", "download_locator", _dataset_download_url(dataset)),
        ("instrument_platform", "platform", dataset["platform"]),
        ("instrument_model", "instrument_model", dataset["instrument_model"]),
    ]
    return [(f, raw, str(v).strip()) for f, raw, v in facts if v not in (None, "") and str(v).strip()]


def _sample_external_identifier(sample: sqlite3.Row) -> str:
    accession = (sample["biosample_accession"] or "").strip().upper()
    if BIOSAMPLE_RE.fullmatch(accession):
        return accession
    return f"mgrast:{sample['mgrast_sample_id']}"


def _apply_runs(session, study_id, datasets, sample_entities, existing_facts, counts, touched_study_ids, *, apply):
    """One experiment_run entity per MG-RAST dataset, linked to its sample
    (parent_entity_id + derived_from_sample, as workflow/handlers.py does
    for ENA runs). Datasets with no sample in mgrast_samples are counted
    and skipped: a run row needs its sample."""
    for dataset in datasets:
        counts["dataset_rows_checked"] += 1
        sample_id = dataset["mgrast_sample_id"]
        if not sample_id or sample_id not in sample_entities:
            counts["datasets_without_sample"] += 1
            continue
        run_identifier = _dataset_run_identifier(dataset)
        existing_run = session.scalars(
            select(Entity).where(
                Entity.entity_level == EntityLevel.EXPERIMENT_RUN.value,
                Entity.external_identifier == run_identifier,
            )
        ).first()
        counts["run_entities_already_existed" if existing_run is not None else "run_entities_new"] += 1
        run_entity = None
        if apply:
            run_entity = get_or_create_entity(
                session, study_id, EntityLevel.EXPERIMENT_RUN, run_identifier, label=dataset["dataset_name"]
            )
            sample_entity = sample_entities[sample_id]
            get_or_create_entity_relationship(
                session, study_id, run_entity.entity_id, sample_entity.entity_id,
                EntityRelationshipType.DERIVED_FROM_SAMPLE,
            )
            if run_entity.parent_entity_id is None:
                run_entity.parent_entity_id = sample_entity.entity_id
        facts = [(run_entity, EntityLevel.EXPERIMENT_RUN, f) for f in _run_facts(dataset, run_identifier)]
        target_gene = (dataset["target_gene"] or "").strip()
        if target_gene:
            facts.append((sample_entities[sample_id], EntityLevel.SAMPLE, ("target_gene", "target_gene", target_gene)))
        for entity, level, (fact_type, raw_field, value) in facts:
            if entity is not None and (entity.entity_id, fact_type) in existing_facts:
                counts["facts_already_present"] += 1
                continue
            if existing_run is not None and level == EntityLevel.EXPERIMENT_RUN and (existing_run.entity_id, fact_type) in existing_facts:
                counts["facts_already_present"] += 1
                continue
            counts["run_facts_created"] += 1
            touched_study_ids.add(study_id)
            if apply:
                session.add(
                    RawFact(
                        study_id=entity.study_id,
                        entity_id=entity.entity_id,
                        entity_level=level.value,
                        fact_type_candidate=fact_type,
                        raw_field_name=raw_field,
                        raw_value=value,
                        source_locator=SOURCE_LOCATOR,
                        support_type=SupportType.STRUCTURED_SOURCE.value,
                        extraction_method="mgrast_enrichment_join",
                    )
                )
                existing_facts.add((entity.entity_id, fact_type))


def apply_enrichment(
    session,
    mgrast_db_path: Path,
    *,
    apply: bool,
    projects: set[str] | None = None,
    runs: bool = False,
    enqueue_discovery: bool = False,
) -> dict:
    samples_by_project = _mgrast_samples_by_project(mgrast_db_path)
    datasets_by_project = _mgrast_datasets_by_project(mgrast_db_path) if runs else {}

    project_ids = list(
        session.scalars(
            select(ExternalIdentifier.identifier_value).where(
                ExternalIdentifier.identifier_type == IdentifierType.MGRAST_PROJECT_ID.value
            )
        ).all()
    )
    study_ids_by_project: dict[str, set[str]] = {}
    for study_id, project_id in session.execute(
        select(ExternalIdentifier.study_id, ExternalIdentifier.identifier_value).where(
            ExternalIdentifier.identifier_type == IdentifierType.MGRAST_PROJECT_ID.value
        )
    ).all():
        study_ids_by_project.setdefault(project_id, set()).add(study_id)
    if projects is not None:
        project_ids = [p for p in dict.fromkeys(project_ids) if p in projects]
        study_ids_by_project = {p: sids for p, sids in study_ids_by_project.items() if p in projects}
    else:
        project_ids = list(dict.fromkeys(project_ids))

    counts = {
        "studies_with_mgrast_identifier": len({sid for sids in study_ids_by_project.values() for sid in sids}),
        "studies_matched_to_mgrast_samples": 0,
        "sample_rows_checked": 0,
        "sample_entities_new": 0,
        "sample_entities_already_existed": 0,
        "facts_created": 0,
        "facts_already_present": 0,
        "projects_in_list_without_study": sorted(projects - set(study_ids_by_project)) if projects is not None else [],
        "dataset_rows_checked": 0,
        "datasets_without_sample": 0,
        "run_entities_new": 0,
        "run_entities_already_existed": 0,
        "run_facts_created": 0,
        "discovery_tasks_queued": 0,
    }
    touched_study_ids: set[str] = set()

    existing_facts = {
        (entity_id, fact_type)
        for entity_id, fact_type in session.execute(
            select(RawFact.entity_id, RawFact.fact_type_candidate).where(RawFact.source_locator == SOURCE_LOCATOR)
        ).all()
    }

    for project_id in project_ids:
        samples = samples_by_project.get(project_id)
        study_ids = study_ids_by_project.get(project_id, set())
        if not samples or not study_ids:
            continue
        for study_id in study_ids:
            counts["studies_matched_to_mgrast_samples"] += 1
            sample_entities: dict[str, Entity | None] = {}
            for sample in samples:
                counts["sample_rows_checked"] += 1
                accession = _sample_external_identifier(sample)

                existing_entity = session.scalars(
                    select(Entity).where(Entity.entity_level == EntityLevel.SAMPLE.value, Entity.external_identifier == accession)
                ).first()
                if existing_entity is not None:
                    counts["sample_entities_already_existed"] += 1
                else:
                    counts["sample_entities_new"] += 1

                entity = None
                if apply:
                    entity = get_or_create_entity(session, study_id, EntityLevel.SAMPLE, accession, label=sample["sample_name"])
                sample_entities[sample["mgrast_sample_id"]] = entity

                for field, fact_type in MGRAST_FIELD_TO_FACT_TYPE:
                    value = sample[field]
                    if value in (None, ""):
                        continue
                    if existing_entity is not None and (existing_entity.entity_id, fact_type) in existing_facts:
                        counts["facts_already_present"] += 1
                        continue
                    counts["facts_created"] += 1
                    touched_study_ids.add(study_id)
                    if apply:
                        session.add(
                            RawFact(
                                study_id=entity.study_id,
                                entity_id=entity.entity_id,
                                entity_level=EntityLevel.SAMPLE.value,
                                fact_type_candidate=fact_type,
                                raw_field_name=field,
                                raw_value=str(value),
                                source_locator=SOURCE_LOCATOR,
                                support_type=SupportType.STRUCTURED_SOURCE.value,
                                extraction_method="mgrast_enrichment_join",
                            )
                        )
                        existing_facts.add((entity.entity_id, fact_type))

            if runs:
                _apply_runs(
                    session, study_id, datasets_by_project.get(project_id, []), sample_entities,
                    existing_facts, counts, touched_study_ids, apply=apply,
                )

    if enqueue_discovery:
        study_ids_in_scope = {sid for p in project_ids for sid in study_ids_by_project.get(p, set())}
        with_paper = set(
            session.scalars(
                select(ExternalIdentifier.study_id).where(
                    ExternalIdentifier.study_id.in_(study_ids_in_scope),
                    ExternalIdentifier.identifier_type.in_((IdentifierType.DOI.value, IdentifierType.PMID.value)),
                )
            ).all()
        ) if study_ids_in_scope else set()
        counts["discovery_tasks_queued"] = len(with_paper)
        if apply:
            for study_id in sorted(with_paper):
                enqueue_task(session, TaskType.DISCOVER_IDENTIFIERS, study_id=study_id)

    if apply:
        session.flush()

    needing_remap = sorted(
        session.scalars(
            select(Task.study_id).where(
                Task.task_type == TaskType.MAP_FAIRE.value,
                Task.status == TaskStatus.COMPLETED.value,
                Task.study_id.in_(touched_study_ids),
            )
        ).all()
    ) if touched_study_ids else []

    counts["studies_touched"] = len(touched_study_ids)
    counts["studies_needing_remap"] = needing_remap
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mgrast-db", type=Path, default=Path("data/seed_discovery/mgrast_paper_seeds.sqlite"))
    parser.add_argument("--apply", action="store_true", help="Actually write the entities/facts; otherwise dry-run only.")
    parser.add_argument("--projects", type=Path, help="CSV with an mgrast_project column: only these projects.")
    parser.add_argument("--runs", action="store_true", help="Also add experiment runs from mgrast_datasets.")
    parser.add_argument("--enqueue-discovery", action="store_true",
                        help="Queue DISCOVER_IDENTIFIERS for in-scope studies with a DOI or PMID.")
    args = parser.parse_args()
    projects = read_project_list(args.projects) if args.projects else None

    with session_scope() as session:
        result = apply_enrichment(
            session, args.mgrast_db, apply=args.apply, projects=projects,
            runs=args.runs, enqueue_discovery=args.enqueue_discovery,
        )

    if projects is not None:
        print(f"Projects in {args.projects}: {len(projects)}; without a study in the database: "
              f"{len(result['projects_in_list_without_study'])}")
        for p in result["projects_in_list_without_study"][:20]:
            print(f"  {p}")

    print(f"Studies with an MG-RAST project identifier:                  {result['studies_with_mgrast_identifier']}")
    print(f"Studies matched to real MG-RAST sample rows:                 {result['studies_matched_to_mgrast_samples']}")
    print(f"Sample rows checked:                                         {result['sample_rows_checked']}")
    print(f"Sample entities {'created' if args.apply else 'that would be created'}:" + " " * 16 + f"{result['sample_entities_new']}")
    print(f"Sample entities already existing (merged via accession):     {result['sample_entities_already_existed']}")
    print(f"New facts {'written' if args.apply else 'that would be written'}:" + " " * 24 + f"{result['facts_created']}")
    print(f"Facts already present (skipped, safe re-run):                {result['facts_already_present']}")
    if args.runs:
        print(f"Dataset rows checked:                                        {result['dataset_rows_checked']}")
        print(f"Datasets skipped (no matching sample):                       {result['datasets_without_sample']}")
        print(f"Run entities {'created' if args.apply else 'that would be created'}:" + " " * 19 + f"{result['run_entities_new']}")
        print(f"Run entities already existing:                               {result['run_entities_already_existed']}")
        print(f"Run/target-gene facts {'written' if args.apply else 'that would be written'}:" + " " * 12 + f"{result['run_facts_created']}")
    if args.enqueue_discovery:
        print(f"Discovery tasks {'queued' if args.apply else 'to queue'} (studies with DOI/PMID):          {result['discovery_tasks_queued']}")
    print(f"Studies touched:                                             {result['studies_touched']}")

    if result["studies_needing_remap"]:
        remap = result["studies_needing_remap"]
        print(f"\n{len(remap)} touched studies already completed MAP_FAIRE before this ran -- these won't")
        print("show these new facts in their FAIRe export until explicitly re-mapped:")
        for study_id in remap[:20]:
            print(f"  {study_id}")
        if len(remap) > 20:
            print(f"  ... and {len(remap) - 20} more")

    if not args.apply:
        print("\nDry run only -- pass --apply to write these sample entities/facts.")


if __name__ == "__main__":
    main()
