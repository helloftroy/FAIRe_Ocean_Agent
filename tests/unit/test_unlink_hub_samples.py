"""scripts/unlink_hub_samples.py: reviewed hub links go, the sample stays
with its owner; cited links and samples with no other study stay
(2026-12-19, explore.md A2t)."""
import csv
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fair_ocean_agent.database.models import (
    Base, Entity, EntityStudy, ExternalIdentifier, RawFact, Study,
)

ROOT = Path(__file__).resolve().parents[2]


def _db(tmp_path: Path) -> Path:
    path = tmp_path / "t.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        for sid in ("STUDY-HUB", "STUDY-OWN", "STUDY-OTHER"):
            s.add(Study(study_id=sid, title=sid, marine_relevance_status="relevant"))
        s.flush()
        # the hub's paper text names PRJEB9: links to PRJEB9 samples are reanalysis and stay
        s.add(ExternalIdentifier(study_id="STUDY-HUB", identifier_type="bioproject_accession",
                                 identifier_value="PRJEB9", source="europe_pmc_fulltext_identifier_scan"))
        # entity, home, accession, other links
        ents = [
            ("E1", "STUDY-OWN", "SAMEA1", ["STUDY-HUB"]),   # hub holds the owner's sample: unlink
            ("E2", "STUDY-HUB", "SAMEA2", ["STUDY-OWN"]),   # hub is home: re-home to the owner
            ("E3", "STUDY-OTHER", "SAMEA3", ["STUDY-HUB"]),  # cited project: stays
            ("E4", "STUDY-HUB", "SAMEA4", []),               # only in the hub: never orphaned
        ]
        for eid, home, acc, others in ents:
            s.add(Entity(entity_id=eid, study_id=home, entity_level="sample", external_identifier=acc,
                         root_study_id=home))
            s.flush()
            s.add(EntityStudy(entity_id=eid, study_id=home, relationship_type="is_home_of",
                              confidence="structured_source"))
            for o in others:
                s.add(EntityStudy(entity_id=eid, study_id=o, relationship_type="shares_accession_with",
                                  confidence="structured_source"))
            s.add(RawFact(study_id=home, entity_id=eid, raw_field_name="lat", raw_value="1",
                          fact_type_candidate="lat", entity_level="sample", support_type="structured_source"))
        s.commit()
    return path


def _links(tmp_path: Path) -> Path:
    path = tmp_path / "links.csv"
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["hub_study", "samp_name", "owner_studies", "sample_projects", "reason"])
        w.writerow(["STUDY-HUB", "SAMEA1", "STUDY-OWN", "PRJEB1", "test"])
        w.writerow(["STUDY-HUB", "SAMEA2", "STUDY-OWN", "PRJEB1", "test"])
        w.writerow(["STUDY-HUB", "SAMEA3", "STUDY-OTHER", "PRJEB9", "test"])
        w.writerow(["STUDY-HUB", "SAMEA4", "STUDY-OWN", "PRJEB1", "test"])
    return path


def _run(tmp_path, db, *extra):
    return subprocess.run([sys.executable, str(ROOT / "scripts/unlink_hub_samples.py"), "--db", str(db),
                           "--links", str(_links(tmp_path)), "--out", str(tmp_path / "out"), *extra],
                          capture_output=True, text=True, check=True)


def _study_links(db):
    conn = sqlite3.connect(db)
    out = {}
    for eid, sid in conn.execute("select entity_id, study_id from entity_studies order by 1, 2"):
        out.setdefault(eid, set()).add(sid)
    homes = dict(conn.execute("select entity_id, study_id from entities"))
    return out, homes


def test_dry_run_writes_plan_and_changes_nothing(tmp_path):
    db = _db(tmp_path)
    before = _study_links(db)
    r = _run(tmp_path, db)
    assert "2 to unlink" in r.stdout
    assert _study_links(db) == before
    plan = list(csv.DictReader(open(tmp_path / "out/plan.csv")))
    assert {p["accession"] for p in plan} == {"SAMEA1", "SAMEA2"}
    skipped = {s["samp_name"]: s["why"] for s in csv.DictReader(open(tmp_path / "out/skipped.csv"))}
    assert skipped == {"SAMEA3": "hub paper text names it", "SAMEA4": "no other kept study"}


def test_apply_unlinks_rehomes_and_keeps_cited_and_orphan_links(tmp_path):
    db = _db(tmp_path)
    _run(tmp_path, db, "--apply")
    links, homes = _study_links(db)
    assert links["E1"] == {"STUDY-OWN"}
    assert links["E2"] == {"STUDY-OWN"} and homes["E2"] == "STUDY-OWN"
    assert links["E3"] == {"STUDY-OTHER", "STUDY-HUB"}
    assert links["E4"] == {"STUDY-HUB"}
    conn = sqlite3.connect(db)
    excl = {(a, s) for a, s in conn.execute("select accession, study_id from curation_exclusions")}
    assert ("SAMEA1", "STUDY-HUB") in excl and ("SAMEA2", "STUDY-HUB") in excl
    assert conn.execute("select study_id from raw_facts where entity_id = 'E2'").fetchone()[0] == "STUDY-OWN"
