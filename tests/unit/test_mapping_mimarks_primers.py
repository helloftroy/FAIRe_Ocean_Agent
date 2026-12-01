"""BioSample MIMARKS pcr primers / target gene attributes reach FAIRe
project fields (2026-11-30, explore.md A2c). Values are real ones from the
2026-11-30 export's source_unmapped column.
"""
from fair_ocean_agent.database.enums import EntityLevel, SupportType
from fair_ocean_agent.database.models import Entity, RawFact, StandardizedValue, Study
from fair_ocean_agent.mapping.faire import map_study_to_faire
from fair_ocean_agent.mapping.mimarks_primers import parse_pcr_primers


def test_parses_real_pcr_primers_formats():
    cases = {
        "FWD:CCTACGGGNGGCWGCAG;REV:GACTACHVGGGTATCTAATCC":
            ("CCTACGGGNGGCWGCAG", "GACTACHVGGGTATCTAATCC", None, None),
        "FWD:_{GCTTGTCTCAAAGATTAAGCC}_REV:_{CCTGCTGCCTTCCTTRGA}":
            ("GCTTGTCTCAAAGATTAAGCC", "CCTGCTGCCTTCCTTRGA", None, None),
        "F 5'-CCTACGGGNGGCWGCAG-3' R 5'-GGACTACNVGGGTWTCTAAT-3'":
            ("CCTACGGGNGGCWGCAG", "GGACTACNVGGGTWTCTAAT", None, None),
        "U341F (5-CGGCAACGAGCGCAACCC3) and U806R (5-CCATTGTAGCACGTGTGTAGCC-3)":
            ("CGGCAACGAGCGCAACCC", "CCATTGTAGCACGTGTGTAGCC", "U341F", "U806R"),
        "341F (CCTACGGGNGGCWGCAG)-805R(GACTACHVGGGTATCTAATCC)":
            ("CCTACGGGNGGCWGCAG", "GACTACHVGGGTATCTAATCC", "341F", "805R"),
        "fwd_name: F04mod (5-GCTTGWCTCAAAGATTAAGCC-3) rev_name: R22mod (5-CCTGCTGCCTTCCTTRGA-3)":
            ("GCTTGWCTCAAAGATTAAGCC", "CCTGCTGCCTTCCTTRGA", "F04mod", "R22mod"),
        "Uni18SF: 5-AGG GCA AKY CTG GTG CCA GC-3 and Uni18SR: 5-GRC GGT ATC TRA TCG YCT T-3":
            ("AGGGCAAKYCTGGTGCCAGC", "GRCGGTATCTRATCGYCTT", "Uni18SF", "Uni18SR"),
        "515F/806R": (None, None, "515F", "806R"),
        "27f-338r": (None, None, "27f", "338r"),
        "S-D-Arch-0349-a-S-17/S-D-Arch-0915-a-A-20": (None, None, "S-D-Arch-0349-a-S-17", "S-D-Arch-0915-a-A-20"),
        # not primers: sample codes, region names, sizes
        "V4V37": (None, None, None, None),
        "V4-V5": (None, None, None, None),
        "2kb": (None, None, None, None),
        # one unlabelled sequence: direction unknown, so nothing
        "AGAGTTTGATCCTGGCTCAG": (None, None, None, None),
    }
    for value, (fs, rs, fn, rn) in cases.items():
        got = parse_pcr_primers(value)
        assert (got["forward_sequence"], got["reverse_sequence"], got["forward_name"], got["reverse_name"]) == (
            fs, rs, fn, rn), value


def test_biosample_pcr_primers_and_target_gene_map_to_project_fields(db_session):
    study = Study(title="MIMARKS attributes only")
    db_session.add(study)
    db_session.flush()
    for i in range(2):
        sample = Entity(study_id=study.study_id, entity_level=EntityLevel.SAMPLE.value, external_identifier=f"SAMN{i}")
        db_session.add(sample)
        db_session.flush()
        for field, value in (
            ("pcr primers", "U341F (5-CGGCAACGAGCGCAACCC3) and U806R (5-CCATTGTAGCACGTGTGTAGCC-3)"),
            ("target gene", "16S rRNA"),
            ("target subfragment", "V3-V4"),
        ):
            db_session.add(RawFact(
                study_id=study.study_id, entity_id=sample.entity_id, raw_field_name=field, raw_value=value,
                fact_type_candidate=field, entity_level=EntityLevel.SAMPLE.value,
                support_type=SupportType.STRUCTURED_SOURCE.value,
            ))
    db_session.commit()

    map_study_to_faire(db_session, study.study_id)
    db_session.commit()

    def project_value(field):
        rows = db_session.query(StandardizedValue).filter_by(
            study_id=study.study_id, target_field=field, entity_id=None).all()
        assert len(rows) == 1, field
        return rows[0].standardized_value

    assert project_value("pcr_primer_forward") == "CGGCAACGAGCGCAACCC"
    assert project_value("pcr_primer_reverse") == "CCATTGTAGCACGTGTGTAGCC"
    assert project_value("pcr_primer_name_forward") == "U341F"
    assert project_value("pcr_primer_name_reverse") == "U806R"
    assert "16S rRNA" in project_value("target_gene")
    assert project_value("target_subfragment") == "V3-V4"


def test_paper_sequencing_platform_fills_instrument_with_ena_model_names(db_session):
    from fair_ocean_agent.mapping.paper_instruments import canonical_instruments

    assert canonical_instruments("Illumina Hiseq 2500") == "Illumina HiSeq 2500"
    assert canonical_instruments("FLX Titanium Roche/454 Genome Sequencer") == "454 GS FLX Titanium"
    assert canonical_instruments("Ion Torrent Personal Genome Machine") == "Ion Torrent PGM"
    for not_a_model in ("Illumina", "Macrogen Inc.", "QIIME 2", "LightCycler 480", "ABI 3730"):
        assert canonical_instruments(not_a_model) is None

    study = Study(title="Paper-only instrument")
    db_session.add(study)
    db_session.flush()
    db_session.add(RawFact(
        study_id=study.study_id, raw_field_name="sequencing_platform", raw_value="Illumina MiSeq platform",
        fact_type_candidate="sequencing_platform", entity_level=EntityLevel.STUDY.value,
        support_type=SupportType.EXPLICIT.value,
    ))
    db_session.commit()
    map_study_to_faire(db_session, study.study_id)
    db_session.commit()
    row = db_session.query(StandardizedValue).filter_by(study_id=study.study_id, target_field="instrument").one()
    assert row.standardized_value == "Illumina MiSeq"
