"""scripts/relink_samples.py: every sample ends up linked to the study that
owns its project, over all of its links, with its runs (2026-12-14,
explore.md A2l)."""
import csv
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from fair_ocean_agent.database.models import (
    Base, CurationExclusion, Entity, EntityRelationship, EntityStudy, ExternalIdentifier, RawFact, Study,
)

ROOT = Path(__file__).resolve().parents[2]
CHAIN = "external_identifier_sequence_accession_resolution"


def _db(tmp_path: Path) -> Path:
    path = tmp_path / "t.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        for sid, rel in (("STUDY-W", "relevant"), ("STUDY-X", "relevant"), ("STUDY-T", "relevant"),
                         ("STUDY-R", "relevant"), ("STUDY-G", "relevant"), ("STUDY-P", "relevant"),
                         ("STUDY-O", "unknown"), ("STUDY-C", "relevant"), ("STUDY-V", "relevant")):
            s.add(Study(study_id=sid, title=sid, marine_relevance_status=rel))
        s.flush()
        ids = [
            ("STUDY-T", "PRJNA2", "ena", True),                                # owner of PRJNA2
            ("STUDY-W", "PRJNA2", CHAIN, False),                               # chain: not an owner
            ("STUDY-R", "PRJNA2", "europe_pmc_fulltext_identifier_scan", False),  # paper cites PRJNA2
            ("STUDY-G", "PRJNA7", "gold", True),                               # JGI study, one project per sample
            ("STUDY-P", "PRJEB5", "local_pdf_identifier_scan", False),         # paper: own data found in its text
            ("STUDY-O", "PRJEB5", "ena", True),                                # ENA seed study for the same project
            ("STUDY-P", "PRJEB6", "europe_pmc_fulltext_identifier_scan", False),  # P's data, no primary holder
            ("STUDY-V", "PRJNA2", "ena", False),                               # sibling study, ENA, not primary
        ]
        for sid, v, src, prim in ids:
            s.add(ExternalIdentifier(study_id=sid, identifier_type="bioproject_accession", identifier_value=v,
                                     source=src, is_primary=prim))
        for sid, v, src in (("STUDY-W", "SAMN2", "ncbi_biosample"), ("STUDY-X", "SAMN2", "ena"),
                            ("STUDY-W", "SRR2", CHAIN), ("STUDY-C", "SAMN12", "local_pdf_identifier_scan")):
            s.add(ExternalIdentifier(study_id=sid, identifier_type="biosample_accession", identifier_value=v,
                                     source=src))
        # entity, home, level, accession, parent, other links
        ents = [
            ("E2", "STUDY-W", "sample", "SAMN2", None, ["STUDY-X", "STUDY-R", "STUDY-V"]),
            ("E2x", "STUDY-W", "experiment_run", "SRX2", "E2", []),
            ("E2r", "STUDY-W", "sequencing_run", "SRR2", None, []),       # legacy run: no parent
            ("E7", "STUDY-G", "sample", "SAMN7", None, []),
            ("E5", "STUDY-P", "sample", "SAMEA5", None, ["STUDY-X"]),
            ("ED", "STUDY-W", "sample", "SAMD1", None, []),               # resurrected after a delete
            ("EDr", "STUDY-W", "sequencing_run", "DRR1", None, []),
            ("E8", "STUDY-W", "sample", "SAMN8", None, []),               # non-marine project, no owner
            ("E9", "STUDY-W", "sample", "SAMN9", None, []),               # marine project, no owner yet
            ("E11", "STUDY-T", "sample", "SAMN11", None, ["STUDY-W"]),    # rehomed earlier, reanalysis kept
            ("E12", "STUDY-W", "sample", "SAMN12", None, ["STUDY-C"]),    # C's paper names the sample
            ("E6", "STUDY-P", "sample", "SAMEA6", None, ["STUDY-X"]),     # own, home holds it by text scan only
        ]
        for eid, sid, lvl, acc, parent, others in ents:
            s.add(Entity(entity_id=eid, study_id=sid, entity_level=lvl, external_identifier=acc,
                         parent_entity_id=parent, root_study_id=sid))
            s.flush()
            s.add(EntityStudy(entity_id=eid, study_id=sid, relationship_type="is_home_of",
                              confidence="structured_source"))
            for o in others:
                s.add(EntityStudy(entity_id=eid, study_id=o, relationship_type="shares_accession_with",
                                  confidence="structured_source"))
                s.add(RawFact(study_id=o, entity_id=eid, raw_field_name="x", raw_value="other",
                              fact_type_candidate="x", entity_level=lvl, support_type="structured_source"))
            s.add(RawFact(study_id=sid, entity_id=eid, raw_field_name="lat", raw_value="1",
                          fact_type_candidate="lat", entity_level=lvl, support_type="structured_source"))
        for run, acc in (("E2r", "SAMN2"), ("EDr", "SAMD1")):
            s.add(RawFact(study_id="STUDY-W", entity_id=run, raw_field_name="sample_accession", raw_value=acc,
                          fact_type_candidate="sample_accession", entity_level="sequencing_run",
                          support_type="structured_source"))
        s.add(EntityRelationship(study_id="STUDY-W", from_entity_id="E2x", to_entity_id="E2",
                                 relationship_type="derived_from_sample"))
        s.add(CurationExclusion(level="sample", accession="SAMD1", study_id="STUDY-W", action="deleted",
                                rule="bp_foreign_hub", run_label="curation-2026-11-11"))
        s.add(CurationExclusion(level="sample", accession="SAMN11", study_id="STUDY-W", action="rehomed",
                                rule="rehome_foreign_sample", reason="to STUDY-T (PRJNA2); reanalysis link kept",
                                run_label="rehome-2026-12-12"))
        s.commit()
    return path


def _inputs(tmp_path: Path):
    tp = tmp_path / "true_projects.csv"
    with tp.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["accession", "projects"])
        for acc, p in (("SAMN2", "PRJNA2 SRP2"), ("SAMN7", "PRJNA7"), ("SAMEA5", "PRJEB5 ERP5"),
                       ("SAMN8", "PRJNA8"), ("SAMN9", "PRJNA9"), ("SAMN11", "PRJNA2"), ("SAMN12", "PRJNA2"),
                       ("SAMEA6", "PRJEB6")):
            w.writerow([acc, p])
    audit = tmp_path / "foreign.csv"
    with audit.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["samp_name", "home_study", "studies", "true_projects"])
        for acc in ("SAMN2", "SAMN7", "SAMN8", "SAMN9", "SAMN12"):  # SAMN7: misread by the export audit
            w.writerow([acc, "", "", ""])
    drop = tmp_path / "drop.csv"
    drop.write_text("project,samples\nPRJNA8,1\n")
    return tp, audit, drop


def _run(db, tmp_path, out, *extra):
    tp, audit, drop = _inputs(tmp_path)
    return subprocess.run([sys.executable, str(ROOT / "scripts/relink_samples.py"), "--db", str(db),
                           "--true-projects", str(tp), "--audit", str(audit), "--drop-projects", str(drop),
                           "--out", str(out), *extra], capture_output=True, text=True, check=True).stdout


def _links(c, eid):
    return dict(c.execute("select study_id, relationship_type from entity_studies where entity_id = ?", (eid,)))


def _home(c, eid):
    r = c.execute("select study_id from entities where entity_id = ?", (eid,)).fetchone()
    return r[0] if r else None


def test_plan_is_read_only_and_lists_each_case(tmp_path):
    db = _db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    _run(db, tmp_path, tmp_path / "plan")
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    plan = {r["accession"]: r for r in csv.DictReader(open(tmp_path / "plan" / "plan.csv"))}
    assert plan["SAMN2"]["kind"] == "rehome" and plan["SAMN2"]["to_home"] == "STUDY-T"
    assert set(plan["SAMN2"]["remove"].split()) == {"STUDY-W", "STUDY-X"}
    assert plan["SAMN2"]["keep"] == "STUDY-R STUDY-V"               # citing paper; non-chain holder
    assert "SAMN7" not in plan                                       # its home owns PRJNA7 as primary
    assert plan["SAMEA5"]["kind"] == "prune" and plan["SAMEA5"]["to_home"] == "STUDY-P"
    assert plan["SAMEA5"]["remove"] == "STUDY-X"
    assert "SAMN11" not in plan                                      # kept reanalysis link stays
    assert plan["SAMN12"]["keep"] == "STUDY-C"                       # C's paper names the sample
    deletes = {r["accession"]: r for r in csv.DictReader(open(tmp_path / "plan" / "deletes.csv"))}
    assert set(deletes) == {"SAMD1", "SAMN8"}
    missing = list(csv.DictReader(open(tmp_path / "plan" / "missing_projects.csv")))
    assert [m["project"] for m in missing] == ["PRJNA9"]           # no seed for SAMEA6's PRJEB6
    assert plan["SAMEA6"]["kind"] == "prune" and plan["SAMEA6"]["to_home"] == "STUDY-P"
    assert plan["SAMEA6"]["remove"] == "STUDY-X"
    seeds = list(csv.DictReader(open(tmp_path / "plan" / "seeds_missing_projects.csv")))
    assert seeds[0]["seed_id"] == "relink-PRJNA9" and seeds[0]["bioproject_accession"] == "PRJNA9"


def test_apply_moves_sample_runs_facts_and_drops_wrong_links(tmp_path):
    db = _db(tmp_path)
    _run(db, tmp_path, tmp_path / "a", "--apply")
    c = sqlite3.connect(db)
    assert _home(c, "E2") == "STUDY-T"
    assert _links(c, "E2") == {"STUDY-T": "is_home_of", "STUDY-R": "shares_accession_with",
                               "STUDY-V": "shares_accession_with"}
    for run in ("E2x", "E2r"):                                       # child and legacy run both go along
        assert _home(c, run) == "STUDY-T"
        assert _links(c, run) == {"STUDY-T": "is_home_of"}
    # W's facts moved to T; X's facts about it are gone; R keeps its own
    assert c.execute("select count(*) from raw_facts where entity_id = 'E2' and study_id = 'STUDY-T'").fetchone()[0] == 1
    assert c.execute("select count(*) from raw_facts where entity_id in ('E2','E2x','E2r') "
                     "and study_id in ('STUDY-W','STUDY-X')").fetchone()[0] == 0
    assert c.execute("select count(*) from raw_facts where entity_id = 'E2r' and study_id = 'STUDY-T' "
                     "and fact_type_candidate = 'sample_accession'").fetchone()[0] == 1
    assert c.execute("select study_id from entity_relationships where from_entity_id = 'E2x'").fetchone()[0] == "STUDY-T"
    # the wrong studies lose the sample and run accessions they held
    assert c.execute("select count(*) from external_identifiers where identifier_value in ('SAMN2','SRR2') "
                     "and study_id in ('STUDY-W','STUDY-X')").fetchone()[0] == 0
    ex = set(c.execute("select accession, study_id, action from curation_exclusions where run_label = 'relink-2026-12-14'"))
    assert {("SAMN2", "STUDY-W", "rehomed"), ("SAMN2", "STUDY-W", "unlinked"), ("SAMN2", "STUDY-X", "unlinked")} <= ex
    # SAMN7 untouched; the paper keeps SAMEA5 as home, X's link goes
    assert _links(c, "E7") == {"STUDY-G": "is_home_of"}
    assert _home(c, "E5") == "STUDY-P" and _links(c, "E5") == {"STUDY-P": "is_home_of"}
    assert _home(c, "E6") == "STUDY-P" and _links(c, "E6") == {"STUDY-P": "is_home_of"}
    # resurrected and non-marine samples deleted, with the legacy run
    for eid in ("ED", "EDr", "E8"):
        assert _home(c, eid) is None
    assert c.execute("select count(*) from raw_facts where entity_id in ('ED','EDr','E8')").fetchone()[0] == 0
    # SAMN9 waits for its seed; SAMN11 keeps its reanalysis link; C keeps SAMN12
    assert _home(c, "E9") == "STUDY-W"
    assert _links(c, "E11") == {"STUDY-T": "is_home_of", "STUDY-W": "shares_accession_with"}
    assert _links(c, "E12") == {"STUDY-T": "is_home_of", "STUDY-C": "shares_accession_with"}


def test_second_pass_after_seed_moves_the_waiting_sample_and_nothing_else(tmp_path):
    db = _db(tmp_path)
    _run(db, tmp_path, tmp_path / "a", "--apply")
    with Session(create_engine(f"sqlite:///{db}")) as s:      # what ingest-seeds --primary-only creates
        s.add(Study(study_id="STUDY-N", title="PRJNA9"))
        s.flush()
        s.add(ExternalIdentifier(study_id="STUDY-N", identifier_type="bioproject_accession", identifier_value="PRJNA9",
                                 source="seed", is_primary=True))
        s.commit()
    _run(db, tmp_path, tmp_path / "b", "--apply")
    plan = list(csv.DictReader(open(tmp_path / "b" / "plan.csv")))
    assert [(p["accession"], p["to_home"]) for p in plan] == [("SAMN9", "STUDY-N")]
    c = sqlite3.connect(db)
    assert _links(c, "E9") == {"STUDY-N": "is_home_of"}
    # a third pass has nothing to do
    _run(db, tmp_path, tmp_path / "c")
    s = json.loads((tmp_path / "c" / "summary.json").read_text())
    assert s["plan_rows"] == 0 and s["deletes"] == 0 and s["missing_projects"] == 0


def test_not_owner_list_overrides_a_primary_claim(tmp_path):
    db = _db(tmp_path)
    no = tmp_path / "not_owners.csv"
    no.write_text("study_id,reason\nSTUDY-G,methods paper\n")
    _run(db, tmp_path, tmp_path / "p", "--not-owners", str(no))
    missing = [m["project"] for m in csv.DictReader(open(tmp_path / "p" / "missing_projects.csv"))]
    assert "PRJNA7" in missing


def test_guard_keeps_relinked_samples_out_after_apply(tmp_path):
    """The pipeline guard sees the exclusions this script writes."""
    db = _db(tmp_path)
    _run(db, tmp_path, tmp_path / "a", "--apply")
    from fair_ocean_agent.identity.entity_linking import sample_excluded_from_study
    with Session(create_engine(f"sqlite:///{db}")) as s:
        assert sample_excluded_from_study(s, "STUDY-W", "SAMN2")
        assert sample_excluded_from_study(s, "STUDY-X", "SAMN2")
        assert sample_excluded_from_study(s, "STUDY-W", "SAMN8")
        assert not sample_excluded_from_study(s, "STUDY-T", "SAMN2")
