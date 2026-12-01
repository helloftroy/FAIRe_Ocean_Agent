"""Primer name / sequence detection on sentences from the 2026-11-30 hand
check of 20 papers (explore.md A2b). Each case was missed or wrong before.
"""
from __future__ import annotations

from fair_ocean_agent.extraction.pdf import _normalize_unicode
from fair_ocean_agent.extraction.primer_text import normalize_primer_glyphs
from fair_ocean_agent.extraction.search_flags import detect_controlled_search_facts


def _primers(text: str) -> dict[str, str]:
    facts = detect_controlled_search_facts(
        (("Methods", text),), locator_prefix="paper:test", active_flags=frozenset({"pcr_0_1"})
    )
    return {f.fact_type_candidate: f.raw_value for f in facts if "primer_name" in f.fact_type_candidate
            or "primer_sequence" in f.fact_type_candidate}


def test_and_joined_names_followed_by_primers():
    # 10.1007/s00227-023-04313-1
    got = _primers("515F (Parada) and 806R (Apprill) primers were used to amplify the V4 region of the 16S rRNA gene.")
    assert got["forward_primer_name"] == "515F"
    assert got["reverse_primer_name"] == "806R"


def test_primers_then_and_joined_names():
    # 10.1016/j.marpolbul.2024.116275, 10.1134/S002626171406006X
    got = _primers("The V3-V4 region was amplified using the universal primers 341F and 806R (Klindworth et al., 2013).")
    assert (got["forward_primer_name"], got["reverse_primer_name"]) == ("341F", "806R")
    got = _primers("Amplification was performed using the eubacterial primers 9F and 541R flanking the V1-V3 regions.")
    assert (got["forward_primer_name"], got["reverse_primer_name"]) == ("9F", "541R")


def test_names_with_sequences_split_by_spaces_and_hyphens():
    # 10.1007/s00227-023-04235-y
    got = _primers(
        "The V3 and V4 regions were amplified using the primers 341F (5’–CCT AYG GGRBG- CASCAG-3’) "
        "and 805R (5’–GAC TAC HVGGG TAT C-TAA TCC -3’) (Klindworth et al. 2013)."
    )
    assert got["forward_primer_name"] == "341F"
    assert got["reverse_primer_name"] == "805R"
    assert got["forward_primer_sequence"] == "CCTAYGGGRBGCASCAG"
    assert got["reverse_primer_sequence"] == "GACTACHVGGGTATCTAATCC"


def test_direction_word_names_and_no_english_word_names():
    # 10.1007/s00338-021-02089-8 gave the name "archaeal"
    got = _primers(
        "The V4 region was amplified using the universal bacterial/archaeal forward primer 515f and reverse primer 806r."
    )
    assert got["forward_primer_name"] == "515f"
    assert got["reverse_primer_name"] == "806r"
    # 10.1029/2025JC023738: the reverse name sits before "reverse primers"
    got = _primers(
        "using the universal bacterial 518F forward primer (Muyzer et al., 1993) and a mixture of three "
        "926R reverse primers (Weisburg et al., 1991) in an 8:1:1 ratio."
    )
    assert got["reverse_primer_name"] == "926R"


def test_pdf_glyph_damage_is_repaired():
    # 10.1111/1462-2920.13371 and 10.1128/AEM.72.5.3543-3549.2006
    damaged = (
        "target amplicons were generated using the Earth Microbiome Project (EMB) primers: Euk1391f: "
        "(5 0- GTACACACCGCCCGTC-30) and EukBr: (50- TGA TCC TTCTGCAGGTTCACCTAC-30)(Stoeck et al., 2010)."
    )
    got = _primers(_normalize_unicode(damaged))
    assert got["forward_primer_sequence"] == "GTACACACCGCCCGTC"
    assert got["reverse_primer_sequence"] == "TGATCCTTCTGCAGGTTCACCTAC"
    assert normalize_primer_glyphs("27F (5 /H11032-AGAGTTTGATCCT GGCTCAG-3/H11032)") == "27F (5′-AGAGTTTGATCCT GGCTCAG-3′)"
    assert normalize_primer_glyphs("a 50-year record, 30 min at 5 0- 10 m") == "a 50-year record, 30 min at 5 0- 10 m"


def test_adaptor_and_key_sequences_are_not_primers():
    # 10.1111/mec.12108: 454 adaptors exported as the reverse primer
    got = _primers(
        "Primer 2: (5 ′) Adaptor B + Key + [Reverse primer] (3 ′) (with Adaptor A: 5 ′-CCATCTCATCCCTGC "
        "GTGTCTCCGAC-3′, Adaptor B: 5 ′-CCTATCCCCTGTGT GCCTTGGCAGTC-3′, and Key: 5 ′-TCAG-3′)."
    )
    assert "reverse_primer_sequence" not in got
    assert "forward_primer_sequence" not in got


def test_sequences_of_other_primers_do_not_replace_the_amplicon_pair():
    # 10.1007/s00227-023-04313-1: host barcoding primers in a later sentence
    got = _primers(
        "515F (Parada) and 806R (Apprill) primers were used to amplify the V4 region. "
        "All 24 sponges were sequenced for mitochondrial cytochrome oxidase 1 (COI) and adenosine triphosphate "
        "synthase subunit 6 (ATP6) genes using primer set CI-J2165 (5′-GAA GTT TAT ATT TTA ATT TTACCDGG-3′), "
        "CI-Npor2760 (5′-TCT AGG TAA TCC AGC TAA ACC-3′) and ATP6porF (5 ′-GTA GTC CAG GAT AAT TTA GG-3′), "
        "ATP6porR (5 ′-GTT AAT AGA CAA AAT ACA TAA GCC TG-3′), respectively."
    )
    assert got["forward_primer_name"].startswith("515F")
    assert "forward_primer_sequence" not in got
    assert "reverse_primer_sequence" not in got


def test_species_description_with_universal_primers_is_not_metabarcoding():
    # 10.1099/ijs.0.055517-0 (a "sp. nov." paper): 16S of one isolate
    text = (
        "Strain JLT2008T is proposed as the type strain of Erythrobacter sp. nov. "
        "The 16S rRNA gene was amplified by PCR using two universal primers (B8F and B1510)."
    )
    facts = detect_controlled_search_facts(
        (("Methods", text),), locator_prefix="paper:test", active_flags=frozenset({"pcr_0_1"})
    )
    assert "metabarcoding" not in {f.raw_value for f in facts if f.fact_type_candidate == "assay_type"}
    community = "Bacterial communities were amplified with universal primers and sequenced on an Illumina MiSeq."
    facts = detect_controlled_search_facts(
        (("Methods", community),), locator_prefix="paper:test", active_flags=frozenset({"pcr_0_1"})
    )
    assert "metabarcoding" in {f.raw_value for f in facts if f.fact_type_candidate == "assay_type"}


def test_recovers_pcr_sentences_when_no_methods_heading_was_found():
    """2026-11-30 (explore.md A2b, 10.1111/mec.15698): without a detected
    Methods heading, the PCR paragraph sat in an unsent section."""
    from fair_ocean_agent.extraction.pdf import PdfSection, _recovered_method_sentences

    sections = [
        PdfSection("Abstract", "Platforms change benthic communities. PCRs were performed in three replicates. "
                   "PCR-negative controls were included in each session. We thank the crew.", 1, 1),
        PdfSection("Results", "PCR products differed between stations.", 2, 2),
        PdfSection("REFERENCES", "Smith J (2015) PCR primers. J Mol.", 3, 3),
    ]
    recovered = _recovered_method_sentences(sections, set())
    assert "PCR-negative controls were included" in recovered
    assert "differed between stations" not in recovered
    assert "Smith J" not in recovered
