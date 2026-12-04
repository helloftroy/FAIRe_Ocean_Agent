"""LLM rerun loader (scripts/llm_rerun/load_results.py, 2026-12-01): old
paper facts for covered fields are retired, repository facts and uncovered
paper facts stay, new facts map to FAIRe, several assays get their own
projectMetadata rows."""
import sys
from pathlib import Path

from fair_ocean_agent.database.enums import EntityLevel, ReviewStatus, SupportType
from fair_ocean_agent.database.models import Entity, RawFact, StandardizedValue, Study
from fair_ocean_agent.mapping.faire import map_study_to_faire

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "llm_rerun"))
import load_results  # noqa: E402

Q = "quoted text"


def item(value):
    return {"value": value, "quote": Q}


def result(assays, kind="amplicon", **fields):
    keys = ("neg_cont_0_1", "neg_cont_type", "pos_cont_0_1", "samp_collect_device", "size_frac", "filter_material",
            "samp_vol_we_dna_ext", "samp_store_temp", "samp_store_sol", "samp_store_dur", "nucl_acid_ext_kit",
            "nucl_acid_ext_lysis", "platform", "instrument", "seq_kit", "otu_seq_comp_appr", "otu_db")
    return {"paper_id": "10_1_x", "study_kind": item(kind), "notes": "",
            "fields": {k: (item(fields[k]) if k in fields else None) for k in keys},
            "assays": [{k: (item(a[k]) if k in a else None) for k in load_results.ASSAY_KEYS
                        + load_results.STUDY_ONLY_ASSAY_KEYS} for a in assays]}


def fact(study, fact_type, value, method, level=EntityLevel.STUDY.value, support=SupportType.EXPLICIT.value,
         entity_id=None):
    return RawFact(study_id=study.study_id, entity_id=entity_id, raw_field_name=fact_type, raw_value=value,
                   fact_type_candidate=fact_type, entity_level=level, support_type=support,
                   extraction_method=method, evidence_quote=Q)


def project_values(db_session, study_id, field):
    return sorted((v.entity_id is not None, v.standardized_value) for v in db_session.query(StandardizedValue).filter_by(
        study_id=study_id, target_field=field, target_schema="faire").all() if v.standardized_value)


def test_single_assay_replaces_old_paper_facts_and_keeps_the_rest(db_session):
    study = Study(title="rerun")
    db_session.add(study)
    db_session.flush()
    run = Entity(study_id=study.study_id, entity_level=EntityLevel.SEQUENCING_RUN.value, external_identifier="SRR1")
    db_session.add(run)
    db_session.flush()
    old_gene = fact(study, "target_gene", "18S rRNA", "llm_text_extraction")
    old_name = fact(study, "forward_primer_name", "27F", "deterministic_text_search_flagging")
    repo = fact(study, "instrument_model", "Illumina MiSeq", None, level=EntityLevel.SEQUENCING_RUN.value,
                support=SupportType.STRUCTURED_SOURCE.value, entity_id=run.entity_id)
    uncovered = fact(study, "study_factor", "season", "llm_generated_study_factor")
    db_session.add_all([old_gene, old_name, repo, uncovered])
    db_session.commit()

    res = result([{"target_gene": "16S rRNA", "target_subfragment": "V4", "pcr_primer_name_forward": "515F",
                   "pcr_primer_name_reverse": "806R", "pcr_primer_forward": "GTGYCAGCMGCCGCGGTAA"}],
                 neg_cont_0_1="1", platform="Illumina", otu_db="SILVA 138")
    regex_rows = [{"fact_type_candidate": "forward_primer_name", "entity_level": "study", "raw_value": "515F",
                   "evidence_quote": Q, "source_locator": "rerun", "support_type": "explicit",
                   "extraction_method": "deterministic_text_search_flagging", "confidence_metadata": {}}]
    counts = load_results.load_study(db_session, study.study_id, "10_1_x", res, regex_rows, "claude-sonnet-5-5")
    db_session.commit()

    assert counts["retired_llm"] == 1 and counts["retired_regex"] == 1
    assert counts["added_regex"] == 0  # forward_primer_name is covered by the LLM result
    for f, rejected in ((old_gene, True), (old_name, True), (repo, False), (uncovered, False)):
        db_session.refresh(f)
        assert (f.review_status == ReviewStatus.REJECTED.value) == rejected, f.fact_type_candidate

    map_study_to_faire(db_session, study.study_id)
    db_session.commit()
    assert project_values(db_session, study.study_id, "target_gene") == [(False, "16S rRNA")]
    assert project_values(db_session, study.study_id, "pcr_primer_name_forward") == [(False, "515F")]
    assert project_values(db_session, study.study_id, "pcr_primer_forward") == [(False, "GTGYCAGCMGCCGCGGTAA")]
    assert project_values(db_session, study.study_id, "otu_db") == [(False, "SILVA 138")]
    assert any(v == "1" or v.startswith("1") for _, v in project_values(db_session, study.study_id, "neg_cont_0_1"))


def test_several_assays_get_one_project_row_each(db_session):
    study = Study(title="two markers")
    db_session.add(study)
    db_session.commit()
    res = result([{"target_gene": "16S rRNA", "pcr_primer_name_forward": "515F", "pcr_primer_name_reverse": "806R"},
                  {"target_gene": "18S rRNA", "target_subfragment": "V9", "pcr_primer_name_forward": "1391F",
                   "pcr_primer_name_reverse": "EukBr"}])
    load_results.load_study(db_session, study.study_id, "10_1_x", res, [], "codex gpt-5.6-sol")
    db_session.commit()
    assays = db_session.query(Entity).filter_by(study_id=study.study_id, entity_level=EntityLevel.ASSAY.value).all()
    assert sorted(a.label for a in assays) == ["16S rRNA 515F/806R", "18S rRNA V9 1391F/EukBr"]
    map_study_to_faire(db_session, study.study_id)
    db_session.commit()
    genes = project_values(db_session, study.study_id, "target_gene")
    assert sorted(v for _, v in genes) == ["16S rRNA", "18S rRNA"] and all(per_assay for per_assay, _ in genes)


def test_non_amplicon_study_has_no_assays_and_an_other_assay_type():
    facts = load_results.candidates(result([], kind="isolate_or_culture"), "m")
    assert [(f["fact_type"], f["raw_value"]) for f in facts if f["fact_type"] in ("assay_type", "study_kind")] == [
        ("study_kind", "isolate_or_culture"), ("assay_type", "other: isolate or culture")]


def test_paper_only_study_with_assay_entities_is_still_exported(db_session, tmp_path):
    """2026-12-04: assay entities have home EntityStudy links; the export
    must not mistake them for links to another study's samples."""
    import csv

    from fair_ocean_agent.exports.faire import export_faire

    study = Study(title="two markers, no deposited data")
    db_session.add(study)
    db_session.commit()
    res = result([{"target_gene": "16S rRNA", "pcr_primer_name_forward": "515F"},
                  {"target_gene": "18S rRNA", "pcr_primer_name_forward": "1391F"}])
    load_results.load_study(db_session, study.study_id, "10_1_x", res, [], "claude-sonnet-5-5")
    db_session.commit()
    map_study_to_faire(db_session, study.study_id)
    db_session.commit()
    export_faire(db_session, tmp_path, tables=["projectMetadata"])
    with open(tmp_path / "projectMetadata.csv", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["internal_study_id"] == study.study_id]
    assert sorted(r["target_gene"] for r in rows) == ["16S rRNA", "18S rRNA"]
