"""scripts/rehome_samples.py: samples filed under the wrong study move to
the study that owns their BioProject (explore.md A2j, 2026-12-12)."""
import csv
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fair_ocean_agent.database.models import Base, Entity, EntityStudy, ExternalIdentifier, RawFact, Study

ROOT = Path(__file__).resolve().parents[2]


def _db(tmp_path: Path) -> Path:
    path = tmp_path / "t.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        for sid, title in (("STUDY-W", "Human feces from Italy"), ("STUDY-T", "Coastal seawater"),
                           ("STUDY-R", "Reanalysis of public data")):
            s.add(Study(study_id=sid, title=title, marine_relevance_status="relevant"))
        s.flush()
        ids = [
            ("STUDY-W", "bioproject_accession", "PRJEB1", "gold"),            # W's own project
            ("STUDY-W", "bioproject_accession", "PRJNA2", "external_identifier_sequence_accession_resolution"),  # chain
            ("STUDY-W", "biosample_accession", "SAMN2", "ncbi_biosample"),    # the wrong sample
            ("STUDY-W", "bioproject_accession", "PRJNA9", "external_identifier_sequence_accession_resolution"),  # chain, no owner
            ("STUDY-T", "bioproject_accession", "PRJNA2", "ena"),             # T owns PRJNA2 (primary, below)
            ("STUDY-R", "bioproject_accession", "PRJNA2", "europe_pmc_fulltext_identifier_scan"),  # R cites PRJNA2
        ]
        for sid, t, v, src in ids:
            s.add(ExternalIdentifier(study_id=sid, identifier_type=t, identifier_value=v, source=src,
                                     is_primary=(sid, v) in {("STUDY-T", "PRJNA2"), ("STUDY-W", "PRJEB1")}))
        # a second hub that also got PRJNA2 through ENA, not primary: must not be chosen
        s.add(Study(study_id="STUDY-H", title="Another hub", marine_relevance_status="relevant"))
        s.flush()
        s.add(ExternalIdentifier(study_id="STUDY-H", identifier_type="bioproject_accession", identifier_value="PRJNA2",
                                 source="ena"))
        ents = [("E-own", "STUDY-W", "sample", "SAMEA1", None), ("E-wrong", "STUDY-W", "sample", "SAMN2", None),
                ("E-reuse", "STUDY-R", "sample", "SAMN3", None), ("E-orphan", "STUDY-W", "sample", "SAMN9", None),
                ("E-run", "STUDY-W", "experiment_run", "SRX2", "E-wrong")]
        for eid, sid, lvl, acc, parent in ents:
            s.add(Entity(entity_id=eid, study_id=sid, entity_level=lvl, external_identifier=acc,
                         parent_entity_id=parent, root_study_id=sid))
            s.flush()
            s.add(EntityStudy(entity_id=eid, study_id=sid, relationship_type="is_home_of", confidence="structured_source"))
            s.add(RawFact(study_id=sid, entity_id=eid, raw_field_name="lat", raw_value="1", support_type="structured_source"))
        s.commit()
    return path


def _add_seed_study(db: Path) -> None:
    """What ingest-seeds would create for PRJNA9."""
    with Session(create_engine(f"sqlite:///{db}")) as s:
        s.add(Study(study_id="STUDY-N", title="PRJNA9"))
        s.flush()
        s.add(ExternalIdentifier(study_id="STUDY-N", identifier_type="bioproject_accession", identifier_value="PRJNA9",
                                 source="seed", is_primary=True))
        s.commit()


def _audit(tmp_path: Path) -> Path:
    path = tmp_path / "sample_audit.csv"
    rows = [("SAMEA1", "STUDY-W", "own", "PRJEB1"), ("SAMN2", "STUDY-W", "foreign", "PRJNA2 SRP2"),
            ("SAMN3", "STUDY-R", "foreign", "PRJNA2"), ("SAMN9", "STUDY-W", "foreign", "PRJNA9")]
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["samp_name", "home_study", "studies", "status", "true_projects", "true_project_studies"])
        for name, home, status, tp in rows:
            w.writerow([name, home, home, status, tp, ""])
    return path


def _run(db, audit, out, *extra):
    return subprocess.run([sys.executable, str(ROOT / "scripts/rehome_samples.py"), "--db", str(db), "--audit", str(audit),
                           "--out", str(out), *extra], capture_output=True, text=True, check=True).stdout


def test_dry_run_changes_nothing_and_plans_moves(tmp_path):
    db, audit = _db(tmp_path), _audit(tmp_path)
    out = _run(db, audit, tmp_path / "plan")
    assert "move to an existing study: 2 samples" in out
    assert "1 projects" in out
    moves = {r["accession"]: r for r in csv.DictReader(open(tmp_path / "plan/moves.csv"))}
    assert moves["SAMN2"]["to_study"] == "STUDY-T" and moves["SAMN2"]["keep_link"] == "0"
    assert moves["SAMN3"]["to_study"] == "STUDY-T" and moves["SAMN3"]["keep_link"] == "1"  # R's paper cites PRJNA2
    seeds = list(csv.DictReader(open(tmp_path / "plan/seeds_missing_projects.csv")))
    assert [s["bioproject_accession"] for s in seeds] == ["PRJNA9"]
    c = sqlite3.connect(db)
    assert c.execute("select study_id from entities where entity_id='E-wrong'").fetchone()[0] == "STUDY-W"


def test_apply_moves_samples_runs_facts_and_links(tmp_path):
    db, audit = _db(tmp_path), _audit(tmp_path)
    _run(db, audit, tmp_path / "plan", "--apply")
    c = sqlite3.connect(db)
    q = lambda sql, *a: c.execute(sql, a).fetchall()  # noqa: E731
    assert q("select study_id, root_study_id from entities where entity_id='E-wrong'") == [("STUDY-T", "STUDY-T")]
    assert q("select study_id from entities where entity_id='E-run'") == [("STUDY-T",)]
    assert q("select study_id from entities where entity_id='E-own'") == [("STUDY-W",)]
    assert q("select study_id from raw_facts where entity_id='E-wrong'") == [("STUDY-T",)]
    assert q("select study_id, relationship_type from entity_studies where entity_id='E-wrong'") == [("STUDY-T", "is_home_of")]
    # the reanalysis study keeps a shared link
    assert sorted(q("select study_id, relationship_type from entity_studies where entity_id='E-reuse'")) == [
        ("STUDY-R", "shares_accession_with"), ("STUDY-T", "is_home_of")]
    # W lost the chain identifiers, kept its own project; R kept its citation
    w_ids = {v for (v,) in q("select identifier_value from external_identifiers where study_id='STUDY-W'")}
    assert w_ids == {"PRJEB1"}
    assert q("select count(*) from external_identifiers where study_id='STUDY-R' and identifier_value='PRJNA2'") == [(1,)]
    assert q("select count(*) from curation_exclusions where action='rehomed'") == [(2,)]
    affected = (tmp_path / "plan/affected_studies.txt").read_text().split()
    assert set(affected) == {"STUDY-W", "STUDY-T", "STUDY-R"}


def test_flag_emptied_marks_a_non_marine_study_left_without_samples(tmp_path):
    db, audit = _db(tmp_path), _audit(tmp_path)
    _add_seed_study(db)
    _run(db, audit, tmp_path / "p1", "--apply", "--flag-emptied")
    c = sqlite3.connect(db)
    c.execute("delete from entities where entity_id='E-own'")  # W's own (non-marine) sample, gone in curation
    c.commit()
    out = _run(db, audit, tmp_path / "p2", "--apply", "--flag-emptied")
    assert "1 flagged not_relevant" in out
    assert c.execute("select marine_relevance_status from studies where study_id='STUDY-W'").fetchone()[0] == "not_relevant"


def test_second_run_after_seed_moves_orphans_and_leaves_moved_alone(tmp_path):
    db, audit = _db(tmp_path), _audit(tmp_path)
    _run(db, audit, tmp_path / "plan", "--apply")
    _add_seed_study(db)
    c = sqlite3.connect(db)
    out = _run(db, audit, tmp_path / "plan2", "--apply")
    assert "move to an existing study: 1 samples" in out
    assert c.execute("select study_id from entities where entity_id='E-orphan'").fetchone()[0] == "STUDY-N"
    assert c.execute("select study_id from entities where entity_id='E-wrong'").fetchone()[0] == "STUDY-T"


def test_fetched_and_resolved_accessions_are_not_resolved_again(db_session):
    """The snowball (explore.md A2j): accessions added by a BioSample fetch or
    by sequence resolution must not be resolved to more projects; seed and
    paper-scan accessions still are."""
    from fair_ocean_agent.workflow.handlers import _sequence_source_identifier_values

    db_session.add(Study(study_id="STUDY-S", title="x"))
    db_session.flush()
    for value, src in (("SAMN1", "ena"), ("SAMN2", "ncbi_biosample"), ("SRR3", "external_identifier_sequence_accession_resolution"),
                       ("SRR4", "europe_pmc_fulltext_identifier_scan"), ("SAMN5", None)):
        t = "biosample_accession" if value.startswith("SAM") else "sra_run_accession"
        db_session.add(ExternalIdentifier(study_id="STUDY-S", identifier_type=t, identifier_value=value, source=src))
    db_session.flush()
    assert _sequence_source_identifier_values(db_session, "STUDY-S") == ["SAMN1", "SAMN5", "SRR4"]


def test_drop_projects_deletes_or_unlinks_instead_of_seeding(tmp_path):
    db, audit = _db(tmp_path), _audit(tmp_path)
    with Session(create_engine(f"sqlite:///{db}")) as s:
        for eid, acc in (("E-gut", "SAMN8"), ("E-gut2", "SAMN7")):
            s.add(Entity(entity_id=eid, study_id="STUDY-W", entity_level="sample", external_identifier=acc, root_study_id="STUDY-W"))
            s.flush()
            s.add(EntityStudy(entity_id=eid, study_id="STUDY-W", relationship_type="is_home_of", confidence="structured_source"))
            s.add(RawFact(study_id="STUDY-W", entity_id=eid, raw_field_name="lat", raw_value="1", support_type="structured_source"))
        s.add(Entity(entity_id="E-gut-run", study_id="STUDY-W", entity_level="experiment_run", external_identifier="SRX8",
                     parent_entity_id="E-gut", root_study_id="STUDY-W"))
        # E-gut2 is also linked to the reanalysis study R: only unlinked from W
        s.add(EntityStudy(entity_id="E-gut2", study_id="STUDY-R", relationship_type="shares_accession_with", confidence="structured_source"))
        s.add(ExternalIdentifier(study_id="STUDY-W", identifier_type="bioproject_accession", identifier_value="PRJNA8",
                                 source="external_identifier_sequence_accession_resolution"))
        s.commit()
    with audit.open("a", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["SAMN8", "STUDY-W", "STUDY-W", "foreign", "PRJNA8", ""])
        w.writerow(["SAMN7", "STUDY-W", "STUDY-W", "foreign", "PRJNA8", ""])
    drop = tmp_path / "drop.csv"
    drop.write_text("project,title\nPRJNA8,Human gut\n")
    out = _run(db, audit, tmp_path / "p", "--apply", "--drop-projects", str(drop))
    assert "removed: 2 samples in 1 projects" in out
    seeds = [r["bioproject_accession"] for r in csv.DictReader(open(tmp_path / "p/seeds_missing_projects.csv"))]
    assert seeds == ["PRJNA9"]
    c = sqlite3.connect(db)
    q = lambda sql: c.execute(sql).fetchall()  # noqa: E731
    assert q("select count(*) from entities where entity_id in ('E-gut', 'E-gut-run')") == [(0,)]
    assert q("select study_id from entities where entity_id='E-gut2'") == [("STUDY-R",)]
    assert q("select study_id from entity_studies where entity_id='E-gut2'") == [("STUDY-R",)]
    assert q("select count(*) from raw_facts where entity_id in ('E-gut','E-gut2')") == [(0,)]
    assert q("select count(*) from external_identifiers where identifier_value='PRJNA8'") == [(0,)]
    assert sorted(q("select accession, action from curation_exclusions where rule='rehome_non_marine_project'")) == [
        ("SAMN7", "unlinked"), ("SAMN8", "deleted")]


def test_cleanup_removes_stray_chain_projects_and_misjoined_seeds(tmp_path):
    db, audit = _db(tmp_path), _audit(tmp_path)
    with Session(create_engine(f"sqlite:///{db}")) as s:
        # T's own sample is in PRJNA5, which T got through resolution: supported, stays
        s.add(ExternalIdentifier(study_id="STUDY-T", identifier_type="bioproject_accession", identifier_value="PRJNA5",
                                 source="external_identifier_sequence_accession_resolution"))
        # H (not exported) holds a chain project: removed
        s.add(ExternalIdentifier(study_id="STUDY-H", identifier_type="bioproject_accession", identifier_value="PRJNA6",
                                 source="ncbi_biosample"))
        # a run-1 seed record for PRJNA2 that joined R (R only cites it): removed; T owns PRJNA2 as primary: kept
        for sid in ("STUDY-R", "STUDY-T"):
            s.add(RawFact(study_id=sid, raw_field_name="seed_row", source_locator="seed_file",
                          fact_type_candidate="seed_record", support_type="structured_source",
                          raw_value='{"seed_id":"rehome-PRJNA2","bioproject_accession":"PRJNA2"}'))
        s.commit()
    sup = tmp_path / "supported.csv"
    sup.write_text("study_id,project\nSTUDY-W,\nSTUDY-T,\nSTUDY-R,\nSTUDY-T,PRJNA5\n")
    out = _run(db, audit, tmp_path / "p", "--apply", "--cleanup", str(sup))
    assert "stray project identifiers: 3 of 4" in out  # W's PRJNA2 and PRJNA9 (no own sample) and H's PRJNA6
    c = sqlite3.connect(db)
    q = lambda sql: c.execute(sql).fetchall()  # noqa: E731
    assert q("select study_id from external_identifiers where identifier_value='PRJNA5'") == [("STUDY-T",)]
    assert q("select count(*) from external_identifiers where identifier_value='PRJNA6'") == [(0,)]
    assert q("select study_id from raw_facts where fact_type_candidate='seed_record'") == [("STUDY-T",)]
    assert (tmp_path / "p/not_found.csv").exists()


def test_seed_primary_only_does_not_join_a_citing_study(db_session):
    from fair_ocean_agent.discovery.seed_loader import SeedRow, ingest_seed_row

    db_session.add(Study(study_id="STUDY-C", title="cites it"))
    db_session.flush()
    db_session.add(ExternalIdentifier(study_id="STUDY-C", identifier_type="bioproject_accession", identifier_value="PRJNA77",
                                      source="external_identifier_sequence_accession_resolution"))
    db_session.flush()
    row = SeedRow(seed_id="rehome-PRJNA77", title="Its own title", bioproject_accession="PRJNA77", repository="ena")
    joined = ingest_seed_row(db_session, row)
    assert joined.study_id == "STUDY-C" and not joined.created  # the old behaviour
    own = ingest_seed_row(db_session, row, primary_only=True)
    assert own.created and own.study_id != "STUDY-C"
    again = ingest_seed_row(db_session, row, primary_only=True)
    assert again.study_id == own.study_id and not again.created
