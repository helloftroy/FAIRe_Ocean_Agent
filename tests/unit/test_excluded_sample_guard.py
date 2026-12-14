"""A sample curation took out of a study stays out of that study
(2026-12-14, explore.md A2l): MAP_FAIRE's legacy run materialization and
discovery's fact persistence must not rebuild or re-link it there."""
from __future__ import annotations

from fair_ocean_agent.database.enums import EntityLevel, EntityRelationshipType, SupportType
from fair_ocean_agent.database.models import CurationExclusion, Entity, EntityStudy, RawFact, Source, Study
from fair_ocean_agent.extraction.experiment_runs import materialize_legacy_experiment_runs
from fair_ocean_agent.identity.entity_linking import fact_touches_excluded_sample, sample_excluded_from_study
from fair_ocean_agent.sources.base import EntityLinkCandidate, RawFactCandidate
from fair_ocean_agent.workflow.handlers import _persist_candidate_facts


def _studies(db, n=2):
    out = [Study(title=f"study {i}") for i in range(n)]
    db.add_all(out)
    db.flush()
    return out


def _exclude(db, study_id, accession, action="deleted", level="sample"):
    db.add(CurationExclusion(level=level, accession=accession, study_id=study_id, action=action, rule="test"))
    db.flush()


def _legacy_run(db, study_id, run_acc, sample_acc):
    run = Entity(study_id=study_id, entity_level=EntityLevel.SEQUENCING_RUN.value, external_identifier=run_acc)
    db.add(run)
    db.flush()
    for ftype, value in (("run_accession", run_acc), ("sample_accession", sample_acc)):
        db.add(RawFact(study_id=study_id, entity_id=run.entity_id, raw_field_name=ftype, raw_value=value,
                       fact_type_candidate=ftype, entity_level="sequencing_run",
                       support_type=SupportType.STRUCTURED_SOURCE.value))
    db.flush()
    return run


def _samples(db, accession):
    return db.query(Entity).filter_by(entity_level=EntityLevel.SAMPLE.value, external_identifier=accession).all()


def test_exclusion_lookup_is_per_study_and_per_action(db_session):
    w, t = _studies(db_session)
    _exclude(db_session, w.study_id, "SAMN1", "deleted")
    _exclude(db_session, w.study_id, "SAMN2", "rehomed")
    _exclude(db_session, w.study_id, "SAMN3", "excluded")  # not a sample-removing action
    _exclude(db_session, w.study_id, "PRJNA9", "deleted", level="bioproject")
    assert sample_excluded_from_study(db_session, w.study_id, "SAMN1")
    assert sample_excluded_from_study(db_session, w.study_id, "SAMN2")
    assert not sample_excluded_from_study(db_session, w.study_id, "SAMN3")
    assert not sample_excluded_from_study(db_session, w.study_id, "PRJNA9")
    assert not sample_excluded_from_study(db_session, t.study_id, "SAMN1")
    assert not sample_excluded_from_study(db_session, w.study_id, None)


def test_legacy_run_does_not_rebuild_a_deleted_sample(db_session):
    w, t = _studies(db_session)
    _legacy_run(db_session, w.study_id, "SRR1", "SAMN1")
    _exclude(db_session, w.study_id, "SAMN1", "deleted")
    materialize_legacy_experiment_runs(db_session, w.study_id)
    assert _samples(db_session, "SAMN1") == []
    assert db_session.query(Entity).filter_by(entity_level=EntityLevel.EXPERIMENT_RUN.value).count() == 0


def test_legacy_run_still_builds_a_sample_that_is_not_excluded(db_session):
    w, t = _studies(db_session)
    _legacy_run(db_session, w.study_id, "SRR1", "SAMN1")
    _exclude(db_session, t.study_id, "SAMN1", "deleted")  # excluded elsewhere only
    materialize_legacy_experiment_runs(db_session, w.study_id)
    [sample] = _samples(db_session, "SAMN1")
    assert sample.study_id == w.study_id


def test_legacy_run_does_not_relink_a_rehomed_sample(db_session):
    w, t = _studies(db_session)
    moved = Entity(study_id=t.study_id, entity_level=EntityLevel.SAMPLE.value, external_identifier="SAMN1")
    db_session.add(moved)
    db_session.flush()
    db_session.add(EntityStudy(entity_id=moved.entity_id, study_id=t.study_id, relationship_type="is_home_of",
                               confidence="structured_source"))
    _legacy_run(db_session, w.study_id, "SRR1", "SAMN1")  # run left behind in W
    _exclude(db_session, w.study_id, "SAMN1", "rehomed")
    materialize_legacy_experiment_runs(db_session, w.study_id)
    assert {l.study_id for l in db_session.query(EntityStudy).filter_by(entity_id=moved.entity_id)} == {t.study_id}


def _fact(level, ext, links=()):
    return RawFactCandidate(entity_level=level, fact_type_candidate="lat_lon", raw_field_name="lat_lon",
                            raw_value="10 N 20 W", source_locator="x", entity_external_id=ext,
                            entity_links=list(links))


def test_persist_skips_facts_of_an_excluded_sample(db_session):
    w, t = _studies(db_session)
    src = Source(study_id=w.study_id, source_type="repository_api", source_name="test")
    db_session.add(src)
    db_session.flush()
    _exclude(db_session, w.study_id, "SAMN1", "unlinked")
    run_link = EntityLinkCandidate(entity_level=EntityLevel.SAMPLE, external_identifier="SAMN1",
                                   relationship_type=EntityRelationshipType.DERIVED_FROM_SAMPLE)
    facts = [
        _fact(EntityLevel.SAMPLE, "SAMN1"),                       # the excluded sample itself
        _fact(EntityLevel.SEQUENCING_RUN, "SRR1", [run_link]),   # a run of it
        _fact(EntityLevel.SAMPLE, "SAMN2"),                       # another sample: kept
    ]
    _persist_candidate_facts(db_session, w.study_id, src.source_id, facts, extraction_method="test")
    db_session.flush()
    assert _samples(db_session, "SAMN1") == []
    assert db_session.query(Entity).filter_by(external_identifier="SRR1").count() == 0
    kept = db_session.query(RawFact).filter_by(study_id=w.study_id).all()
    assert len(kept) == 1 and kept[0].entity_id == _samples(db_session, "SAMN2")[0].entity_id
    # no study-wide (entity-less) leftovers from the skipped facts
    assert db_session.query(RawFact).filter_by(study_id=w.study_id, entity_id=None).count() == 0


def test_persist_for_the_owning_study_is_not_affected(db_session):
    w, t = _studies(db_session)
    src = Source(study_id=w.study_id, source_type="repository_api", source_name="test")
    db_session.add(src)
    db_session.flush()
    _exclude(db_session, w.study_id, "SAMN1", "deleted")
    _persist_candidate_facts(db_session, t.study_id, src.source_id, [_fact(EntityLevel.SAMPLE, "SAMN1")],
                             extraction_method="test")
    db_session.flush()
    [sample] = _samples(db_session, "SAMN1")
    assert sample.study_id == t.study_id


def test_fact_check_uses_and_fills_the_cache(db_session):
    w, _t = _studies(db_session)
    _exclude(db_session, w.study_id, "SAMN1", "deleted")
    cache: dict = {}
    assert fact_touches_excluded_sample(db_session, w.study_id, _fact(EntityLevel.SAMPLE, "SAMN1"), cache)
    assert cache == {(w.study_id, "SAMN1"): True}
    assert not fact_touches_excluded_sample(db_session, w.study_id, _fact(EntityLevel.SAMPLE, "SAMN2"), cache)
    assert not fact_touches_excluded_sample(db_session, w.study_id, _fact(EntityLevel.STUDY, None), cache)
