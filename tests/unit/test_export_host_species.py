"""host_species must not repeat the sample's own BioSample organism
(sources/ncbi.py copies organism -> host_species when no host attribute
exists; found 2026-11-30: 85% of samples exported "marine metagenome" as
their host)."""
import csv

from fair_ocean_agent.database.enums import EntityLevel, SupportType
from fair_ocean_agent.database.models import Entity, RawFact, Study
from fair_ocean_agent.exports.faire import export_faire
from fair_ocean_agent.mapping.faire import map_study_to_faire


def _fact(session, study, sample, field, value):
    session.add(RawFact(
        study_id=study.study_id, entity_id=sample.entity_id, raw_field_name=field, raw_value=value,
        fact_type_candidate=field, entity_level="sample", support_type=SupportType.STRUCTURED_SOURCE.value,
    ))


def test_host_species_equal_to_organism_is_dropped(db_session, tmp_path):
    study = Study(title="Coral and seawater")
    db_session.add(study)
    db_session.flush()
    water = Entity(study_id=study.study_id, entity_level=EntityLevel.SAMPLE.value, external_identifier="SAMN1")
    coral = Entity(study_id=study.study_id, entity_level=EntityLevel.SAMPLE.value, external_identifier="SAMN2")
    db_session.add_all([water, coral])
    db_session.flush()
    _fact(db_session, study, water, "organism", "marine metagenome")
    _fact(db_session, study, water, "host_species", "marine metagenome")
    _fact(db_session, study, coral, "organism", "coral metagenome")
    _fact(db_session, study, coral, "host_species", "Acropora millepora")
    db_session.commit()
    map_study_to_faire(db_session, study.study_id)
    db_session.commit()

    export_faire(db_session, tmp_path, tables=["sampleMetadata"])

    with (tmp_path / "sampleMetadata.csv").open() as f:
        hosts = {r["samp_name"]: r["host_species"] for r in csv.DictReader(f)}
    assert hosts == {"SAMN1": "", "SAMN2": "Acropora millepora"}
