"""scripts/faire_strict: R19p ENVO pattern rules, R26 unmapped attributes,
sample kind, R27 primer table, R28 assay type (2026-12-15, explore.md A2m)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "faire_strict"))
import correct_to_faire as ctf  # noqa: E402
from ontology import load_envo, load_pattern_map, resolve_envo_label  # noqa: E402

LOCAL = "env_" + "local_scale"


@pytest.fixture(scope="module")
def envo():
    return load_envo()


def test_every_pattern_label_is_one_live_term(envo):
    rules = load_pattern_map(envo)  # raises on a label that is not exactly one live ENVO term
    assert {"env_medium", "env_broad_scale", LOCAL} <= set(rules)


@pytest.mark.parametrize("column,value,label", [
    ("env_medium", "water", "liquid water"),
    ("env_medium", "surface seawater", "seawater"),
    ("env_medium", "mangrove wetland sediment", "mangrove biome sediment"),
    ("env_medium", "sediment (6~8 cm), mercer subglacial lake", "lake sediment"),
    ("env_medium", "surface marine sediments", "marine sediment"),
    ("env_medium", "trench sediment", "deep marine sediment"),
    ("env_medium", "coral mucus", "mucus material"),
    ("env_medium", "bioreactors innoculated with microbial mats from alkaline soda lake", "microbial mat material"),
    ("env_medium", "water (saline)", "saline water"),
    ("env_broad_scale", "mangrove wetland", "mangrove biome"),
    ("env_broad_scale", "small lake biome", "small freshwater lake biome"),
    ("env_broad_scale", "deep-sea sediments", "marine benthic biome"),
    ("env_broad_scale", "spsg", "marine pelagic biome"),
    ("env_broad_scale", "environmental > aquatic > marine > coastal", "marine biome"),
    (LOCAL, "offshore", "marine pelagic zone"),
    (LOCAL, "sediment (6~8 cm), mercer subglacial lake", "lake bed"),
    (LOCAL, "deep-sea sediments", "sea floor"),
])
def test_pattern_rules(envo, column, value, label):
    hit = resolve_envo_label(envo, value, column)
    assert hit is not None and hit[0].label == label


@pytest.mark.parametrize("column,value", [
    ("env_medium", "2225"),
    ("env_medium", "1% yeast extract, 2% gelatin, 0.1% starch, 10% human blood"),
    ("env_medium", "coral"),
    ("env_medium", "deep subsurface water"),
    ("env_broad_scale", "host-associated"),
    ("env_broad_scale", "watershed biome"),
])
def test_values_that_stay_other(envo, column, value):
    assert resolve_envo_label(envo, value, column) is None


def test_parse_source_unmapped_keeps_gold_path_together():
    attrs = ctf.parse_source_unmapped(
        "GOLD Ecosystem Classification: Environmental | Aquatic | Marine | Coastal | Unclassified | strain: K12")
    assert attrs["gold ecosystem classification"] == "Environmental | Aquatic | Marine | Coastal | Unclassified"
    assert attrs["strain"] == "K12"


def test_fill_from_source_unmapped():
    log = ctf.Log()
    row = {"decimalLatitude": "", "decimalLongitude": "", "env_medium": "", "env_broad_scale": "", "geo_loc_name": ""}
    attrs = ctf.parse_source_unmapped(
        "latitude start: 12.5 S | longitude start: 45.25 | environmental material label: sea water | "
        "GOLD Ecosystem Classification: Environmental | Aquatic | Marine | sampling site: Station 7")
    ctf.fill_from_source_unmapped(row, attrs, log)
    assert (row["decimalLatitude"], row["decimalLongitude"]) == ("-12.5", "45.25")
    assert row["env_medium"] == "sea water"
    assert row["env_broad_scale"] == "Environmental > Aquatic > Marine"
    assert row["geo_loc_name"] == ""  # a station name is not a country or sea


def test_joined_lat_lon():
    assert ctf._lat_lon_from({"latitude and longitude": "34.38 N 92.83 W"}) == (34.38, -92.83)
    assert ctf._lat_lon_from({"lat-lon": "95 N 10 E"}) is None


@pytest.mark.parametrize("attrs,row,kind", [
    ({}, {"samp_category": "negative control"}, "control"),
    ({"completeness score": "90"}, {}, "MAG or bin"),
    ({"completeness_estimated": "54.81%", "metagenomic": "TRUE"}, {}, "MAG or bin"),
    ({"derived-from": "This BioSample is a metagenomic assembly obtained from the BioSample: SAMN09093795",
      "metagenomic": "1"}, {}, "MAG or bin"),
    ({"subsrc_note": "Genome binned from sequencing reads"}, {}, "MAG or bin"),
    ({"derived-from": "SAMN09093795", "metagenomic": "1"}, {}, "environmental"),
    ({"completeness score": "90", "sorting technology": "FACS"}, {}, "single-cell genome"),
    ({"strain": "K12"}, {}, "isolate or strain"),
    ({"strain": "K12", "metagenome_source": "x"}, {}, "environmental"),
    ({"tissue": "gill"}, {}, "organism or tissue"),
    ({"cncb_sample_type": "Plant sample"}, {}, "organism or tissue"),
    ({}, {"host_species": "Porites lobata"}, "host-associated"),
    ({}, {"host_species": "marine sediment"}, "environmental"),
    ({}, {"samp_category": "sample", "decimalLatitude": "", "materialSampleID": "x"}, "no source metadata"),
    ({}, {"samp_category": "sample", "decimalLatitude": "10"}, "environmental"),
])
def test_sample_kind(attrs, row, kind):
    assert ctf.sample_kind(row, attrs) == kind


def test_assay_type_from_target_gene_then_library_strategy():
    log = ctf.Log()
    row = {"assay_type": "", "target_gene": "16S rRNA (SSU prokaryote)"}
    ctf.fill_assay_type({}, row, log)
    assert row["assay_type"] == "metabarcoding"
    row = {"assay_type": "", "target_gene": ""}
    ctf.fill_assay_type({"x_library_strategy": "WGS/METAGENOMIC (40) | AMPLICON/METAGENOMIC (10) | OTHER (1)"}, row, log)
    assert row["assay_type"] == "other: shotgun metagenomics | metabarcoding"
    row = {"assay_type": "", "target_gene": ""}
    ctf.fill_assay_type({"x_library_strategy": "OTHER/OTHER (5)"}, row, log)
    assert row["assay_type"] == ""


def test_primer_sequence_from_name(monkeypatch):
    monkeypatch.setattr(ctf, "_PRIMER_TABLE", {("515fy", "forward"): "GTGYCAGCMGCCGCGGTAA",
                                               ("926r", "reverse"): "CCGYCAATTYMTTTRAGTTT"})
    log, extras = ctf.Log(), {}
    row = {"pcr_primer_name_forward": "515F-Y", "pcr_primer_forward": "", "pcr_primer_name_reverse": "926R | 806R",
           "pcr_primer_reverse": ""}
    ctf.fill_primer_sequences(row, extras, log)
    assert row["pcr_primer_forward"] == "GTGYCAGCMGCCGCGGTAA"
    assert row["pcr_primer_reverse"] == ""  # 806R not in the table: no partial fill
    assert extras == {"pcr_primer_forward__from_name_table": "1"}


def test_placeholders_are_missing():
    term = ctf.load_checklist()["targetTaxonomicAssay"]
    assert ctf._correct_item(term, "not found")[0] == "missing: not provided"


def test_515f_override_is_caporaso():
    assert ctf._load_primer_table()[("515f", "forward")] == "GTGCCAGCMGCCGCGGTAA"
    assert ctf._load_primer_table()[("515fy", "forward")] == "GTGYCAGCMGCCGCGGTAA"


@pytest.mark.parametrize("row,want,flag", [
    ({"targetTaxonomicAssay": "seawater metagenome", "assay_type": "metabarcoding",
      "target_gene": "16S rRNA (SSU prokaryote)"}, "Bacteria | Archaea", "16S rRNA (SSU prokaryote)"),
    ({"targetTaxonomicAssay": "teleost fishes", "assay_type": "metabarcoding",
      "target_gene": "12S rRNA (SSU mitochondria)"}, "teleost fishes", None),
    ({"targetTaxonomicAssay": "Porites lutea", "assay_type": "other: whole genome sequencing",
      "target_gene": ""}, "", None),
    ({"targetTaxonomicAssay": "", "assay_type": "metabarcoding",
      "target_gene": "other: 16S rRNA"}, "", None),
    ({"targetTaxonomicAssay": "", "assay_type": "metabarcoding",
      "target_gene": "18S rRNA (SSU eukaryote) | COI"}, "Eukaryota | Metazoa", "18S rRNA (SSU eukaryote) | COI"),
])
def test_target_taxa(row, want, flag):
    extras = {}
    ctf.fix_target_taxa(row, extras, ctf.Log())
    assert row["targetTaxonomicAssay"] == want
    assert extras.get(ctf.TAXA_DEFAULT_FLAG) == flag


def test_depth_rules():
    log, extras = ctf.Log(), {}
    row = {"minimumDepthInMeters": "", "maximumDepthInMeters": "", "env_medium": "seawater"}
    ctf.fill_depth_before(row, {"sd_depth_m": "5-10"}, extras, log)
    assert (row["minimumDepthInMeters"], row["maximumDepthInMeters"]) == ("5", "10")
    row = {"minimumDepthInMeters": "", "maximumDepthInMeters": "", "env_medium": "surface seawater"}
    ctf.fill_depth_before(row, {}, extras, log)
    assert row["minimumDepthInMeters"] == "0" and extras["depth__from_surface_wording"] == "1"
    row = {"minimumDepthInMeters": "", "maximumDepthInMeters": "", "env_medium": "surface sediment"}
    ctf.fill_depth_before(row, {"depth_sample": "3 cm"}, {}, log)
    assert row["minimumDepthInMeters"] == ""  # cm and sediment: left alone
    row = {"minimumDepthInMeters": "", "maximumDepthInMeters": "missing: not provided"}
    ctf.depth_not_applicable(row, "organism or tissue", log)
    assert row["minimumDepthInMeters"] == row["maximumDepthInMeters"] == "not applicable"
    row = {"minimumDepthInMeters": "", "maximumDepthInMeters": ""}
    ctf.depth_not_applicable(row, "environmental", log)
    assert row["minimumDepthInMeters"] == ""


def test_broad_scale_level_and_default():
    log, extras = ctf.Log(), {}
    row = {"env_broad_scale": "coral reef [ENVO:00000150]", "env_medium": ""}
    ctf.fix_broad_scale(row, "environmental", extras, log)
    assert row["env_broad_scale"] == "marine coral reef biome [ENVO:01000049]"
    extras = {}
    row = {"env_broad_scale": "missing: not provided", "env_medium": "lake water [ENVO:04000007]"}
    ctf.fix_broad_scale(row, "environmental", extras, log)
    assert row["env_broad_scale"] == "freshwater lake biome [ENVO:01000252]"
    assert extras["env_broad_scale__default_from_medium"] == "lake water [ENVO:04000007]"
    row = {"env_broad_scale": "", "env_medium": "seawater [ENVO:01001964]"}
    ctf.fix_broad_scale(row, "isolate or strain", {}, log)
    assert row["env_broad_scale"] == "other: isolate or strain"
    row = {"env_broad_scale": "", LOCAL: "marine pelagic biome [ENVO:01000023] | coral reef [ENVO:00000150]",
           "env_medium": ""}
    ctf.fix_broad_scale(row, "environmental", {}, log)
    assert row[LOCAL] == "marine pelagic zone [ENVO:00000208] | coral reef [ENVO:00000150]"


def test_study_curation_fills_empty_broad_scale():
    log, extras = ctf.Log(), {}
    row = {"env_broad_scale": "", "env_medium": "", "internal_study_id": "STUDY-ae45ac2b0e06474b80e0"}
    ctf.fix_broad_scale(row, "environmental", extras, log)
    assert row["env_broad_scale"] == "marine pelagic biome [ENVO:01000023]"
    assert extras["env_broad_scale__study_curation"] == "STUDY-ae45ac2b0e06474b80e0"


@pytest.mark.parametrize("column,item,want", [
    ("nucl_acid_ext_lysis", "bead beating (stainless steel beads, TissueLyser II)", ["physical"]),
    ("nucl_acid_ext_lysis", "lysozyme; Proteinase K and SDS", ["enzymatic", "chemical"]),
    ("nucl_acid_ext_lysis", "65 C incubation; mechanical lysis at 6,000 rpm", ["physical", "thermal"]),
    ("nucl_acid_ext_lysis", "single-cell whole genome amplification", []),
    ("nucl_acid_ext_sep", "AMPure XP purification", ["magnetic beads"]),
    ("nucl_acid_ext_sep", "The PCR product was mixed with clean-up buffer and beads then washed twice in ethanol and eluted", []),
    ("filter_material", "Supor (polyethersulfone) membrane", ["polyethersulfone"]),
    ("filter_material", "PVDF (Sterivex)", []),
    ("filter_material", "Sterivex", []),
])
def test_method_keywords(column, item, want):
    assert ctf._method_keywords(column, item) == want


def test_filter_diameter_number():
    assert ctf._plain_number("filter_diameter", "47-mm diameter") == ["47"]
    assert ctf._plain_number("filter_diameter", "25 mm diameter | 47 mm") == []


@pytest.mark.parametrize("row,gene", [
    ({"target_gene": "other: 16S rRNA", "target_subfragment": "V4"}, "16S rRNA (SSU prokaryote)"),
    ({"target_gene": "other: 16S rRNA", "pcr_primer_name_forward": "Bakt_341F"}, "16S rRNA (SSU prokaryote)"),
    ({"target_gene": "other: 16S rRNA", "pcr_primer_name_forward": "515F-Y"}, "16S rRNA (SSU prokaryote)"),
    ({"target_gene": "other: 16S rRNA | 18S rRNA (SSU eukaryote)", "target_subfragment": "V4"},
     "16S rRNA (SSU prokaryote) | 18S rRNA (SSU eukaryote)"),
    ({"target_gene": "other: bacterial 16S rRNA gene"}, "16S rRNA (SSU prokaryote)"),
    ({"target_gene": "other: 16S rRNA"}, "other: 16S rRNA"),
    ({"target_gene": "other: 16S rRNA", "pcr_primer_name_forward": "16Sar"}, "other: 16S rRNA"),
    ({"target_gene": "other: 16S rRNA", "pcr_primer_name_forward": "Fish16SF", "target_subfragment": "V4"},
     "other: 16S rRNA"),
    ({"target_gene": "COI | other: 16S rRNA", "target_subfragment": "V4"}, "COI | other: 16S rRNA"),
])
def test_bare_16s(row, gene):
    row = {"target_subfragment": "", "pcr_primer_name_forward": "", "pcr_primer_name_reverse": "", **row}
    ctf.fix_bare_16s(row, {}, ctf.Log())
    assert row["target_gene"] == gene
