#!/usr/bin/env python3
"""Make a strict-FAIRe copy of the FAIRe export, for the NOAA fill-in.

Reads the original export (never modified) and writes, to OUTPUT_DIR:

- projectMetadata.csv, sampleMetadata.csv, experimentRunMetadata.csv:
  only FAIRe v1.0.2 terms (plus internal_study_id, kept on purpose),
  in the FAIRe template's column order, values corrected by the rules
  below.
- extras_<table>.csv: every value that left the FAIRe columns (dropped
  non-FAIRe columns, evidence text split off a 0/1 field), keyed by
  internal_study_id (+ samp_name / lib_id), so nothing is lost.
- changes_<table>.csv: every distinct change, aggregated:
  column, rule, original value, new value, number of cells.
- review_other.csv: every value that could not be mapped without
  guessing and was written as "other: <original>" (user decision
  2026-11-10: use "other: ..." for these even where FAIRe does not
  allow "other", and review them by hand).

The rules are documented one by one in correct_to_faire.md (repo root),
using the rule ids below. Reference: reference/faire/VERSIONS.md.

Usage:
    python scripts/faire_strict/correct_to_faire.py \\
        data/snapshots/faire_2026-11 data/snapshots/faire_2026-11_strict
"""
from __future__ import annotations

import collections
import csv
import re
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checklist import (  # noqa: E402
    LIST_SEPARATOR,
    MISSING_VALUE_TERMS,
    REPO,
    TABLES,
    Term,
    is_number,
    load_checklist,
)
from geo import resolve_geo  # noqa: E402
from env_vars import ALL_COLUMNS as ENV_VAR_COLUMNS, env_values  # noqa: E402
from ontology import ENVO_BRANCH, load_envo, load_obi_sequencers, normalise_label, resolve_envo_tokens, resolve_instrument  # noqa: E402

csv.field_size_limit(10**9)

FULL_TEMPLATE = REPO / "reference/faire/FAIRe_checklist/FAIRe_checklist_v1.0.2_FULLtemplate.xlsx"
KEEP_EXTRA_COLUMNS = ("internal_study_id",)  # user decision 2026-11-10
SIDECAR_KEYS = {
    "projectMetadata": ("internal_study_id",),
    "sampleMetadata": ("internal_study_id", "samp_name"),
    "experimentRunMetadata": ("internal_study_id", "samp_name", "lib_id"),
}

# --- R03 missing values -------------------------------------------------
# Exact INSDC wording (FAIRe guidelines). Case variants and the bare
# category words our sources use are mapped to the matching category.
_MISSING_ALIASES = {
    "missing": "missing: not provided",
    "not provided": "missing: not provided",
    "not collected": "missing: not collected",
    "restricted access": "missing: restricted access",
    "missing: not reported": "missing: not provided",
    # INSDC's own spellings of the same categories (FAIRe nests them):
    "missing: control sample": "not applicable: control sample",
    "missing: sample group": "not applicable: sample group",
    "missing: synthetic construct": "missing: not collected: synthetic construct",
    "missing: lab stock": "missing: not collected: lab stock",
    "missing: third party data": "missing: not collected: third party data",
    "missing: data agreement established pre-2023": "missing: not provided: data agreement established pre-2023",
    "missing: endangered species": "missing: restricted access: endangered species",
    "missing: human-identifiable": "missing: restricted access: human-identifiable",
    # Placeholders our sources and our own extraction write (2026-12-15,
    # explore.md A2m): "not found" is the extraction's "the paper does
    # not say" (2,012 targetTaxonomicAssay cells), the others are
    # submitters' blanks. None of them is a value.
    "not found": "missing: not provided",
    "na": "missing: not provided",
    "n/a": "missing: not provided",
    "none": "missing: not provided",
    "null": "missing: not provided",
    "nan": "missing: not provided",
    "unknown": "missing: not provided",
    "not available": "missing: not provided",
    "not determined": "missing: not provided",
}

# --- R05 units that equal a term's standard unit ------------------------
_NUM_FWD = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_UNIT_PATTERNS = {
    "degree Celsius": r"(?:°|º|◦|˚|o)?\s*C|℃|degrees?\s*C(?:elsius)?|deg\.?\s*C",
    "basepairs": r"bp|bps|base[\s-]?pairs?",
    "cycles": r"cycles?",
    "meter": r"m|meters?|metres?",
    "mm": r"mm|millimet(?:er|re)s?",
    "mm2": r"mm2|mm²",
    "µm": r"µm|μm|um|microns?|micromet(?:er|re)s?",
    "nM": r"nM",
    "%": r"%",
    "reads": r"reads?",
}
_CASE_INSENSITIVE_UNITS = frozenset({"degree Celsius", "basepairs", "cycles", "reads", "%"})
# R05b: a filter pore size given in µM (micromolar) can only be a typo for
# µm. Separate rule id so it can be rejected on review.
_SIZE_FRAC_MICROMOLAR = re.compile(rf"^({_NUM_FWD})(?:\s*-\s*({_NUM_FWD}))?\s*-?\s*(?:µM|μM|uM)$")
# Short lead-in words seen before a value ("stored at -80 °C"). Only these
# exact phrases are removed; anything longer stays unmapped.
_LEAD_IN = r"(?:(?:stored|kept|frozen|maintained|store)\s+at\s+|at\s+)?"
_NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"


def _normalise_number_text(text: str) -> str:
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    text = re.sub(r"(^|\s)-\s+(?=\d)", r"\1-", text)  # "- 80" -> "-80"
    return text.strip()


def _number_with_standard_unit(term: Term, item: str) -> str | None:
    pattern = _UNIT_PATTERNS.get(term.unit)
    if pattern is None:
        return None
    text = _normalise_number_text(item)
    match = re.fullmatch(
        rf"{_LEAD_IN}({_NUM})(?:\s*-\s*({_NUM}))?\s*-?\s*(?:{pattern})\.?",
        text,
        # Case matters for metric units (µm is not µM, m is not M).
        flags=re.IGNORECASE if term.unit in _CASE_INSENSITIVE_UNITS else 0,
    )
    if match is None:
        return None
    low, high = match.group(1), match.group(2)
    return f"{low}-{high}" if high else low


# --- R08 platform ---------------------------------------------------------
# Keyword -> FAIRe platform (INSDC platform names). Checked in order.
_PLATFORM_KEYWORDS = (
    (r"illumina|miseq|hiseq|novaseq|nextseq|iseq|genome analy[sz]er|hiscan|solexa", "ILLUMINA"),
    (r"\b454\b|gs ?flx|gs junior|roche|pyroseq|titanium", "LS454"),
    (r"ion torrent|ion ?pgm|ion s5|ion proton|ion gene ?studio|\bpgm\b", "ION_TORRENT"),
    (r"nanopore|minion|gridion|promethion|flongle|\bont\b", "OXFORD_NANOPORE"),
    (r"pacbio|pacific biosciences|sequel|\brs ?ii\b|\bsmrt", "PACBIO_SMRT"),
    (r"dnbseq|dnb-?seq|mgiseq|mgi ?seq|\bmgi\b", "DNBSEQ"),
    (r"bgiseq|bgi-?seq", "BGISEQ"),
    (r"sanger|capillary|abi ?3\d{2,3}|3730|3130|3500|applied biosystems", "CAPILLARY"),
    (r"element|aviti", "ELEMENT"),
    (r"helicos", "HELICOS"),
    (r"genapsys", "GENAPSYS"),
    (r"ultima", "ULTIMA"),
)


def _map_platform(item: str) -> str | None:
    low = item.lower()
    hits = {platform for pattern, platform in _PLATFORM_KEYWORDS if re.search(pattern, low)}
    return hits.pop() if len(hits) == 1 else None  # two platforms named: do not guess


# --- column-specific controlled vocabulary maps --------------------------
# original (lowercased, stripped) -> FAIRe value. Only unambiguous ones.
_VOCAB_MAPS: dict[str, dict[str, str]] = {
    "assay_type": {
        "qpcr": "targeted",
        "quantitative pcr": "targeted",
        "ddpcr": "targeted",
        "digital pcr": "targeted",
    },
    "amp_vis_method": {
        "agarose gel electrophoresis": "gel electrophoresis",
        "agarose gel": "gel electrophoresis",
        "gel electrophoresis": "gel electrophoresis",
        "electrophoresis": "gel electrophoresis",
        "1% agarose gel electrophoresis": "gel electrophoresis",
        "1.5% agarose gel electrophoresis": "gel electrophoresis",
        "2% agarose gel electrophoresis": "gel electrophoresis",
        "quantitative pcr": "qPCR",
        "real-time pcr": "qPCR",
        "droplet digital pcr": "dPCR",
        "ddpcr": "dPCR",
    },
    "lib_layout": {
        "paired": "paired end",
        "paired-end": "paired end",
        "single": "single end",
        "single-end": "single end",
    },
}

# R04: evidence text appended to 0/1 project fields by our extraction.
_EVIDENCE_BOOLEAN_COLUMNS = ("neg_cont_0_1", "pos_cont_0_1")
# Decision D3 (pending user review): "0 | no control/blank mention found"
# means the paper does not mention controls, not that none were used.
_NO_MENTION_EVIDENCE = "no control/blank mention found"
_NO_MENTION_VALUE = "missing: not provided"

def _float_at_least(limit: float):
    def check(value: str) -> bool:
        try:
            return float(value) >= limit
        except ValueError:
            return False
    return check


# F01: flagged for review, values left unchanged (no guessing).
_PLAUSIBILITY_FLAGS = (
    ("samp_store_temp", _float_at_least(50), "storage temperature >= 50 degC; minus sign possibly lost in PDF text"),
)

_BOOLEAN_WORDS = {"yes": "1", "true": "1", "no": "0", "false": "0"}


# R13: reviewed phrase -> FAIRe term rules, one per line with a reason,
# in maps/controlled_terms.csv. Matched against the whole item after
# normalising (lowercase, hyphens/dashes to spaces, spaces collapsed,
# trailing period removed), and only for short items: a sentence is never
# reduced to a term.
_MAP_FILE = Path(__file__).resolve().parent / "maps/controlled_terms.csv"
_MAX_MAPPED_WORDS = 8


def _load_term_maps() -> dict[str, list[tuple[re.Pattern, str, str]]]:
    maps: dict[str, list[tuple[re.Pattern, str, str]]] = collections.defaultdict(list)
    with _MAP_FILE.open(newline="") as handle:
        for row in csv.DictReader(handle):
            maps[row["column"]].append((re.compile(row["pattern"]), row["faire_value"], row["rule"]))
    return maps


_TERM_MAPS = _load_term_maps()


def _normalise_phrase(item: str) -> str:
    text = item.lower().replace("\u2010", " ").replace("\u2011", " ").replace("\u2013", " ").replace("-", " ")
    return re.sub(r"\s+", " ", text).strip().rstrip(".")


def _map_phrase(column: str, item: str) -> tuple[str, str] | None:
    if column not in _TERM_MAPS or len(item.split()) > _MAX_MAPPED_WORDS:
        return None
    phrase = _normalise_phrase(item)
    for pattern, value, rule in _TERM_MAPS[column]:
        if pattern.fullmatch(phrase):
            return value, rule
    return None


class Log:
    def __init__(self) -> None:
        self.changes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.other: collections.Counter = collections.Counter()
        self.flags: collections.Counter = collections.Counter()
        self.kinds: collections.Counter = collections.Counter()

    def change(self, table: str, column: str, rule: str, old: str, new: str) -> None:
        if old != new:
            self.changes[table][(column, rule, old, new)] += 1


# --- R14 number + unit pairs ----------------------------------------------
# FAIRe keeps the number and its unit in separate columns. "15 ml" in the
# value column becomes 15 and unit "mL" -- only when every number in the
# cell has the same unit and the unit column is empty or already agrees.
# No unit conversion (e.g. µL is not in FAIRe's volume list: decision D6).
_UNIT_PAIRS = {
    "sampleMetadata": (
        ("samp_vol_we_dna_ext", "samp_vol_we_dna_ext_unit"),
        ("samp_size", "samp_size_unit"),
        ("pump_flow_rate", "pump_flow_rate_unit"),
        ("concentration", "concentration_unit"),
        ("host_tot_mass", "host_tot_mass_unit"),
        ("host_height", "host_height_unit"),
        ("host_length", "host_length_unit"),
    ),
}
# FAIRe terms we add as columns even though the original export lacks them.
_ADDED_COLUMNS = {
    "projectMetadata": (
        "pcr_assay_lod", "pcr_assay_lod_unit", "pcr_assay_loq", "pcr_assay_loq_unit", "thresholdQuantificationCycle",
    ),
    # R25: environmental variables parsed out of the env-var extras columns.
    "sampleMetadata": ("concentration_unit", "neg_cont_type", "pos_cont_type", "detected_notDetected", *ENV_VAR_COLUMNS),
}
_UNIT_SYNONYMS = {
    "mL": ("ml", "milliliter", "milliliters", "millilitre", "millilitres"),
    "L": ("l", "liter", "liters", "litre", "litres"),
    "mg": ("mg", "milligram", "milligrams"),
    "g": ("g", "gram", "grams", "gr"),
    "kg": ("kg", "kilogram", "kilograms"),
    "cm2": ("cm2", "cm²"),
    "m2": ("m2", "m²"),
    "cm3": ("cm3", "cm³", "cc"),
    "m3": ("m3", "m³"),
    "µL": ("μL", "µl", "μl", "ul", "uL", "microliter", "microliters", "microlitre", "microlitres"),
    "mm": ("mm",),
    "cm": ("cm",),
    "m": ("m",),
    "L/min": ("l/min", "l min-1", "l min−1", "l min^-1", "liters per minute", "litres per minute", "lpm"),
    "L/h": ("l/h", "l/hr", "l h-1", "l h−1", "liters per hour", "litres per hour"),
    "L/s": ("l/s", "l s-1", "l s−1"),
    "m3/s": ("m3/s",), "m3/min": ("m3/min",), "m3/h": ("m3/h",),
    "ng/µl": ("ng/µl", "ng/μl", "ng/ul", "ng µl-1", "ng μl-1", "ng µl−1", "ng μl−1", "ng/µl-1"),
    "copies/µl": ("copies/µl", "copies/μl", "copies/ul", "copies µl-1", "copies μl-1"),
}
# Decision D6 (2026-11-10): keep µL as a unit (not in FAIRe's volume list;
# no conversion to mL), still split from the number.
_D6_EXTRA_UNITS = frozenset({"µL"})
_UNIT_LOOKUP = {syn: canonical for canonical, syns in _UNIT_SYNONYMS.items() for syn in (canonical, *syns)}
# Matched case-insensitively except where case changes the meaning
# (m vs M, ml vs ML).
_CASE_SENSITIVE_UNIT_KEYS = frozenset({"g", "kg", "m", "ml", "mm", "cm", "mg", "m2", "m3", "cm2", "cm3"})


def _canonical_unit(text: str, allowed: tuple[str, ...]) -> str | None:
    """FAIRe spelling of a unit, if it is one of this unit term's allowed
    values. Case is kept for the metric prefixes that need it (mL vs ML)."""
    key = re.sub(r"\s+", " ", text.strip()).rstrip(".")
    canonical = _UNIT_LOOKUP.get(key)
    if canonical is None and key.lower() not in _CASE_SENSITIVE_UNIT_KEYS:
        canonical = _UNIT_LOOKUP.get(key.lower())
    if canonical is None and key in ("mL", "Ml"):  # ml spelled with capital L
        canonical = "mL"
    return canonical if canonical in allowed or canonical in _D6_EXTRA_UNITS else None


_NUM_UNIT = re.compile(rf"^(?:approximately |approx\.? |~ ?|ca\.? )?({_NUM_FWD})(?:\s*-\s*({_NUM_FWD}))?\s*-?\s*(.+)$")


def _split_unit_pairs(table: str, row: dict[str, str], terms: dict[str, Term], log: Log) -> None:
    for value_col, unit_col in _UNIT_PAIRS.get(table, ()):
        value = row.get(value_col) or ""
        if not value or value_col not in terms or unit_col not in terms:
            continue
        allowed = terms[unit_col].vocabulary
        items = _split_items(value)
        numbers, units = [], set()
        for item in items:
            text = _normalise_number_text(item)
            if is_number(text):
                numbers.append(text)
                continue
            match = _NUM_UNIT.match(text)
            unit = _canonical_unit(match.group(3), allowed) if match else None
            if unit is None:
                numbers = None
                break
            low, high = match.group(1), match.group(2)
            numbers.append(f"{low}-{high}" if high else low)
            units.add(unit)
        if not numbers or not units or len(units) != 1:
            continue
        unit = units.pop()
        existing = row.get(unit_col) or ""
        existing_units = {_canonical_unit(u, allowed) or u for u in _split_items(existing)}
        if existing and existing_units != {unit}:
            continue  # unit column disagrees: leave both for review
        new_value = LIST_SEPARATOR.join(dict.fromkeys(numbers))
        log.change(table, value_col, "R14_number_unit_split", value, new_value)
        if not existing:
            log.change(table, unit_col, "R14_number_unit_split", "(empty)", unit)
        row[value_col] = new_value
        row[unit_col] = unit


# --- R25 environmental variables ---------------------------------------------
# scripts/faire_strict/env_vars.py. Fills an empty FAIRe column only; the
# source text stays in x_env_var_block / x_pulled_env_var in extras. Logged
# compactly (source column -> "(number)") so the change log stays small.
def _apply_env_vars(row: dict[str, str], log: Log) -> None:
    found = env_values(row.get("x_env_var_block", ""), row.get("x_pulled_env_var", ""))
    for term, (number, unit, rule, _source) in found.items():
        if row.get(term):
            continue
        source = "(x_env_var_block)" if rule.startswith("R25a") else "(x_pulled_env_var)"
        row[term] = number
        log.change("sampleMetadata", term, rule, source, "(number)")
        if unit is not None and not row.get(f"{term}_unit"):
            row[f"{term}_unit"] = unit
            log.change("sampleMetadata", f"{term}_unit", rule, source, unit)


# --- R15 target_gene ---------------------------------------------------------
# Unambiguous gene names -> FAIRe target_gene terms (whole item, normalised
# like R13). 16S alone is ambiguous in FAIRe (SSU prokaryote vs LSU
# mitochondria) and is decided from the row's target taxa (R15b/R15c), else
# left to D0. ITS1/ITS2 subregions also go to target_subfragment (R15d).
_TARGET_GENE_PATTERNS = (
    (r"(18 ?s|ssu eukaryot\w*)( rrna| rdna| ribosomal rna)?( gene)?( ssu)?( rrna)?( gene)?", "18S rRNA (SSU eukaryote)"),
    (r"28 ?s( rrna| rdna| ribosomal rna)?( gene)?", "28S rRNA (LSU eukaryote)"),
    (r"(mt ?)?12 ?s( rrna| rdna| ribosomal rna)?( gene)?", "12S rRNA (SSU mitochondria)"),
    (r"23 ?s( rrna| rdna| ribosomal rna)?( gene)?", "23S rRNA (LSU prokaryote)"),
    (r"(mt ?16 ?s|mitochondrial 16 ?s)( rrna| rdna| ribosomal rna)?( gene)?", "16S rRNA (LSU mitochondria)"),
    (r"16 ?s( rrna| rdna)? ssu|ssu 16 ?s( rrna| rdna)?", "16S rRNA (SSU prokaryote)"),
    (r"co ?1|cox ?1|coi|cytochrome (c )?oxidase( subunit)? (i|1)|mitochondrial cytochrome c oxidase subunit i( \(coi\))?", "COI"),
    (r"cyt ?b|cytochrome b", "CytB"),
    (r"its ?[12]?( region| rdna| rrna)?|internal transcribed spacer( [12])?( region)?", "ITS"),
    (r"(bacterial|archaeal|comammox) ?amoa", "amoA"),
)
_TARGET_GENE_RE = [(re.compile(p), v) for p, v in _TARGET_GENE_PATTERNS]
_PLAIN_16S = re.compile(r"16 ?s( rrna| rdna| ribosomal rna| ribsosomal rna)?( gene| genes)?")
_PROKARYOTE_WORDS = re.compile(r"bacteri|archae|prokaryot|microb|cyanobacter", re.IGNORECASE)
_ANIMAL_WORDS = re.compile(
    r"vertebrat|fish|amphib|mammal|animal|metazoa|invertebrat|mollus|crustac|insect|arthropod|bird|reptil|"
    r"chordat|elasmobranch|shark|teleost|actinopter|cetacea|turtle",
    re.IGNORECASE,
)
_ITS_SUBREGION = re.compile(r"its ?-?([12])|internal transcribed spacer ([12])", re.IGNORECASE)


def _target_gene_item(item: str, row: dict[str, str]) -> tuple[str, str] | None:
    phrase = _normalise_phrase(item)
    for pattern, value in _TARGET_GENE_RE:
        if pattern.fullmatch(phrase):
            return value, "R15_target_gene_name"
    if _PLAIN_16S.fullmatch(phrase):
        assay, scope = row.get("targetTaxonomicAssay", ""), row.get("targetTaxonomicScope", "")
        prokaryote = bool(_PROKARYOTE_WORDS.search(assay) or _PROKARYOTE_WORDS.search(scope))
        animal_any = bool(_ANIMAL_WORDS.search(assay) or _ANIMAL_WORDS.search(scope))
        if prokaryote and not animal_any:
            return "16S rRNA (SSU prokaryote)", "R15b_16S_prokaryote_from_target_taxa"
        if _ANIMAL_WORDS.search(scope) and not prokaryote:
            return "16S rRNA (LSU mitochondria)", "R15c_16S_mitochondrial_from_target_taxa"
    return None


# --- R16 samp_category from the sample label (decision D4, 2026-11-10) --------
# Clear negative / positive control keywords -> that category; other
# "control"/"ctrl" labels (usually an experimental control treatment) ->
# "other: Ctrl" (user: keep Ctrl as Ctrl); everything else -> "sample".
_NEGATIVE_LABEL = re.compile(
    r"blank(?![ _-]?spring)|(?<![a-z])ntc(?![a-z])|no[nt]?[ _-]?template|negative[ _-]?control|"
    r"neg[ _-]?(ctrl|control|cont)\b|extraction[ _-]?(blank|control)|field[ _-]?(blank|control)|kit[ _-]?(blank|control)",
    re.IGNORECASE,
)
_POSITIVE_LABEL = re.compile(
    r"mock[ _-]?(microbial |fungal |bacterial )?comm|mockmix|mock[ _-]?mixture|mock (virome|bacteriome)|"
    r"positive[ _-]?control|pos[ _-]?(ctrl|control)\b|zymo[ _-]?(mock|standard|comm)|^positive$",
    re.IGNORECASE,
)
_CONTROL_LABEL = re.compile(r"ctrl|control", re.IGNORECASE)


def _category_from_label(label: str, log: Log) -> str:
    if label and _NEGATIVE_LABEL.search(label):
        value, rule = "negative control", "R16a_negative_control_from_label"
    elif label and _POSITIVE_LABEL.search(label):
        value, rule = "positive control", "R16b_positive_control_from_label"
    elif label and _CONTROL_LABEL.search(label):
        value, rule = "other: Ctrl", "R16c_ctrl_label"
    else:
        value, rule = "sample", "R16d_default_sample"
    log.change("sampleMetadata", "samp_category", rule, "(label)" if label else "(empty)", value)
    return value


# --- R17 mandatory fields (FAIRe requirement_level M and its condition) ------
# Empty mandatory cell whose condition applies -> "missing: not provided".
# Controls: env_* and coordinates -> "not applicable: control sample".
# Condition not applicable, or unknown for targeted-only terms -> left empty
# (the term is then not mandatory). Values already present are untouched.
_NOT_PROVIDED = "missing: not provided"
_CONTROL_NA = "not applicable: control sample"
_CONTROL_CATEGORIES = ("negative control", "positive control", "PCR standard")
_NEG_TYPE_FROM_LABEL = (
    (re.compile(r"field[ _-]?(blank|control|neg)", re.I), "field negative"),
    (re.compile(r"site[ _-]?(blank|control|neg)", re.I), "site negative"),
    (re.compile(r"extr(action|act)?[ _-]?(blank|control|neg)|kit[ _-]?(blank|control)", re.I), "extraction negative"),
    (re.compile(r"(?<![a-z])ntc(?![a-z])|no[nt]?[ _-]?template|pcr[ _-]?(blank|neg)", re.I), "PCR negative"),
)
_MOCK_COMMUNITY = re.compile(r"mock[ _-]?(microbial |fungal |bacterial )?comm|mockmix|mock[ _-]?mixture", re.I)


def _assay_flags(project_row: dict[str, str]) -> dict[str, bool]:
    assay = project_row.get("assay_type", "")
    return {
        "targeted": "targeted" in _split_items(assay),
        "metabarcoding": "metabarcoding" in _split_items(assay),
        "qpcr": "qPCR" in _split_items(project_row.get("amp_vis_method", "")),
    }


def _fill(table: str, row: dict[str, str], column: str, value: str, rule: str, log: Log) -> None:
    if column in row and not row[column]:
        row[column] = value
        log.change(table, column, rule, "(empty)", value)


def _fill_mandatory(table: str, row: dict[str, str], terms: dict[str, Term], studies: dict[str, dict[str, bool]],
                    label: str, log: Log) -> None:
    if table == "projectMetadata":
        flags = _assay_flags(row)
        if not row.get("pcr_0_1") and (flags["targeted"] or flags["metabarcoding"]):
            _fill(table, row, "pcr_0_1", "1", "R17b_pcr_from_assay_type", log)
        pcr = row.get("pcr_0_1") == "1"
        for col in ("recordedBy", "project_contact", "project_id", "assay_type", "checkls_ver", "pcr_0_1", "assay_name"):
            _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)
        if pcr:
            for col in ("targetTaxonomicAssay", "pcr_primer_forward", "pcr_primer_reverse"):
                _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)
        if flags["targeted"] and row.get("pcr_0_1") != "0":
            for col in ("amp_vis_method", "detection_criteria", "pcr_assay_lod", "pcr_assay_lod_unit",
                        "pcr_assay_loq", "pcr_assay_loq_unit"):
                _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)
            if flags["qpcr"]:
                _fill(table, row, "thresholdQuantificationCycle", _NOT_PROVIDED, "R17_mandatory_missing", log)
        return
    linked = [studies.get(sid, {}) for sid in row.get("internal_study_id", "").split("|")]
    targeted = any(f.get("targeted") for f in linked)
    metabarcoding = any(f.get("metabarcoding") for f in linked)
    if table == "sampleMetadata":
        category = row.get("samp_category", "")
        is_control = category in _CONTROL_CATEGORIES
        for col in ("samp_name", "samp_category", "geo_loc_name", "eventDate", "assay_name"):
            _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)
        for col in ("decimalLatitude", "decimalLongitude", "env_broad_scale", "env_local_scale", "env_medium"):
            if is_control:
                _fill(table, row, col, _CONTROL_NA, "R17_control_not_applicable", log)
            else:
                _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)
        if category == "negative control":
            neg_type = next((t for pattern, t in _NEG_TYPE_FROM_LABEL if pattern.search(label)), None)
            if neg_type:
                _fill(table, row, "neg_cont_type", neg_type, "R17c_neg_cont_type_from_label", log)
            _fill(table, row, "neg_cont_type", _NOT_PROVIDED, "R17_mandatory_missing", log)
        if category == "positive control":
            if _MOCK_COMMUNITY.search(label):
                _fill(table, row, "pos_cont_type", "mock community", "R17c_pos_cont_type_from_label", log)
            _fill(table, row, "pos_cont_type", _NOT_PROVIDED, "R17_mandatory_missing", log)
        if targeted:
            _fill(table, row, "detected_notDetected", _NOT_PROVIDED, "R17_mandatory_missing", log)
        return
    if table == "experimentRunMetadata":
        for col in ("samp_name", "assay_name"):
            _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)
        if targeted:
            _fill(table, row, "pcr_plate_id", _NOT_PROVIDED, "R17_mandatory_missing", log)
        if metabarcoding:
            for col in ("lib_id", "seq_run_id"):
                _fill(table, row, col, _NOT_PROVIDED, "R17_mandatory_missing", log)


# --- R26 values the mapping left in source_unmapped (2026-12-15, A2m) --------
# The export's source_unmapped column holds every repository attribute no
# MappingRule took, as "name: value | name: value". Where a FAIRe field is
# empty and one of these names carries it, the value fills the field and
# then goes through that field's usual rules (ENVO, geography, numbers),
# so it ends up mapped or "other: ...", not missing. Names checked by hand
# on the 2026-12-relink export (field audit A2m).
SOURCE_UNMAPPED = "source_unmapped"
_UNMAPPED_NAMES = {
    "env_medium": ("environmental material label", "environment (material)", "environment material",
                   "environmental material", "environmental material (envo", "env_material", "empo_3", "material"),
    "env_broad_scale": ("environment (biome)", "environment biome", "environment_biome", "env_biome", "biome",
                        "broad-scale environmental context", "broad-scale_environmental_contxt",
                        "broad-scale_environment", "environmental system, biome (envo",
                        "gold ecosystem classification"),
    "env_local_scale": ("environment (feature)", "environment feature", "env_feature",
                        "local environmental context", "local-scale environmental context"),
    "geo_loc_name": ("geographic location, country and/or sea", "geographic location (country and/or sea)",
                     "collection_location", "general_location", "sampling site", "sampling_site", "sd_location",
                     "location", "country", "geographic location (region and locality)"),
}
_LAT_LON_PAIRS = (("latitude start", "longitude start"), ("sampling event, start, latitude", "sampling event, start, longitude"),
                  ("latitude", "longitude"), ("lat", "lon"), ("lat", "long"), ("latitude end", "longitude end"))
_LAT_LON_JOINED = ("latitude and longitude", "latitude_and_longitude", "lat-lon", "lat_lon", "lat lon",
                   "geographic location (latitude and longitude)", "coordinates", "location coordinates")
_COORD = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*°?\s*([NSns])?[\s,;/]+([+-]?\d+(?:\.\d+)?)\s*°?\s*([EWew])?")
_ONE_COORD = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([NSEWnsew])?\s*$")


def parse_source_unmapped(text: str) -> dict[str, str]:
    """"a: 1 | b: x | y | c: 2" -> {"a": "1", "b": "x | y", "c": "2"}: an
    item without its own "name:" belongs to the value before it (GOLD's
    ecosystem path is itself pipe-joined). Names lower-cased."""
    out: dict[str, str] = {}
    last = None
    for part in (text or "").split(" | "):
        name, sep, value = part.partition(":")
        if sep and name.strip() and len(name) <= 80 and not name.strip().isdigit():
            last = name.strip().lower()
            out.setdefault(last, value.strip())
        elif last is not None:
            out[last] = f"{out[last]} | {part.strip()}"
    return out


def _coord(text: str, positive: str, negative: str) -> float | None:
    m = _ONE_COORD.match(text or "")
    if not m:
        return None
    value = float(m.group(1))
    if m.group(2) and m.group(2).upper() == negative:
        value = -abs(value)
    return value


def _lat_lon_from(attrs: dict[str, str]) -> tuple[float, float] | None:
    for lat_key, lon_key in _LAT_LON_PAIRS:
        if lat_key in attrs and lon_key in attrs:
            lat, lon = _coord(attrs[lat_key], "N", "S"), _coord(attrs[lon_key], "E", "W")
            if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon
    for key in _LAT_LON_JOINED:
        m = _COORD.search(attrs.get(key, ""))
        if m:
            lat, lon = float(m.group(1)), float(m.group(3))
            if m.group(2) and m.group(2).upper() == "S":
                lat = -abs(lat)
            if m.group(4) and m.group(4).upper() == "W":
                lon = -abs(lon)
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon
    return None


def _empty(value: str) -> bool:
    return not value or value.lower().startswith("missing") or value.lower() in _MISSING_ALIASES


def fill_from_source_unmapped(row: dict[str, str], attrs: dict[str, str], log: Log) -> None:
    """Runs on the original row, before correct_cell, so the filled value
    gets the field's normal correction."""
    if not attrs:
        return
    if _empty(row.get("decimalLatitude", "")) and _empty(row.get("decimalLongitude", "")):
        coords = _lat_lon_from(attrs)
        if coords:
            row["decimalLatitude"], row["decimalLongitude"] = f"{coords[0]:g}", f"{coords[1]:g}"
            log.change("sampleMetadata", "decimalLatitude", "R26_from_unmapped_attribute", "(empty)", "(source_unmapped)")
            log.change("sampleMetadata", "decimalLongitude", "R26_from_unmapped_attribute", "(empty)", "(source_unmapped)")
    for column, names in _UNMAPPED_NAMES.items():
        if not _empty(row.get(column, "")):
            continue
        for name in names:
            value = attrs.get(name, "").strip()
            if not value or _empty(value):
                continue
            if column == "geo_loc_name":
                if resolve_geo(value) is None:
                    continue  # a station name or a site code, not a country or sea
            else:
                value = value.replace(" | ", " > ")  # GOLD's path is one value, not a list
            row[column] = value
            log.change("sampleMetadata", column, "R26_from_unmapped_attribute", f"({name})", "(source_unmapped)")
            break


# --- Sample kind (2026-12-15, A2m) --------------------------------------------
# What kind of sample a row is, so figures and the website can say why a
# field is missing (an isolate has no environment; a bare sample has no
# metadata at all) instead of counting every gap the same. Read from the
# sample's own unmapped attribute names; written to extras_sampleMetadata
# as x_sample_kind for every sample.
SAMPLE_KIND = "x_sample_kind"
_MAG_NAMES = ("completeness score", "contamination score", "assembly quality", "binning software", "binning parameters",
              "completeness software", "metagenome-assembled genome",
              # NCBI MIMAG spellings (2026-12-19: ~20k MAG samples were
              # labelled environmental without these).
              "completeness_estimated", "completeness estimated", "contamination_estimated",
              "contamination estimated", "completeness_score", "contamination_score")
# A MAG BioSample also says it in a value: derived-from "... is a metagenomic
# assembly obtained from ..." (JGI) or subsrc_note "Genome binned from ...".
_MAG_VALUE = re.compile(r"metagenomic assembly obtained from|genome binned from|binned from (the )?metagenom", re.I)
_MAG_VALUE_NAMES = ("derived-from", "derived_from", "subsrc_note", "note")
_SINGLE_CELL_NAMES = ("single cell or viral particle lysis approach", "wga amplification approach", "wga_amp_appr",
                      "sorting technology", "single_cell_lysis_appr")
_METAGENOME_NAMES = ("metagenome_source", "metagenome-source", "metagenomic source", "metagenomic", "environmental-sample",
                     "environmental_sample")
_ISOLATE_NAMES = ("strain", "isolate", "culture_collection", "culture collection", "type-material", "serovar",
                  "pathotype", "isolation and growth condition")
_TISSUE_NAMES = ("tissue", "breed", "sex", "dev_stage", "development stage", "developmental stage", "cultivar", "ecotype",
                 "cell type", "cell line", "genotype", "age")
_HOST_NAMES = ("host", "host_tissue_sampled", "host common name", "host_common_name", "host_subject_id", "host subject id",
               "host_taxid", "host taxid", "host scientific name")
# host_species also holds habitat words ("lake", "marine sediment",
# "Subsurface shale"): only a binomial species name counts as a host.
_HOST_BINOMIAL = re.compile(r"^(?!.*(metagenome|sediment|water|soil|shale|unidentified|sample))[A-Z][a-z]+ [a-z]{3,}\b")
_ID_COLUMNS = frozenset({"internal_study_id", "samp_name", "samp_category", "assay_name", "materialSampleID"})


def _cncb_kind(sample_type: str) -> str | None:
    low = sample_type.lower()
    if "metagenome" in low or "environmental" in low:
        return None
    if "microbe" in low or "pathogen" in low or "virus" in low:
        return "isolate or strain"
    if "animal" in low or "plant" in low or "human" in low or "model organism" in low or "cell line" in low:
        return "organism or tissue"
    return None


def sample_kind(new_row: dict[str, str], attrs: dict[str, str]) -> str:
    """control | MAG or bin | single-cell genome | isolate or strain |
    organism or tissue | host-associated | no source metadata |
    environmental (first that applies, in this order)."""
    if new_row.get("samp_category", "") in _CONTROL_CATEGORIES:
        return "control"
    names = set(attrs)
    if names & set(_SINGLE_CELL_NAMES):
        return "single-cell genome"
    if names & set(_MAG_NAMES) or any(_MAG_VALUE.search(attrs.get(n, "")) for n in _MAG_VALUE_NAMES):
        return "MAG or bin"
    metagenome = bool(names & set(_METAGENOME_NAMES))
    cncb = _cncb_kind(attrs.get("cncb_sample_type", ""))
    if cncb and not metagenome:
        return cncb
    if not metagenome and names & set(_ISOLATE_NAMES):
        return "isolate or strain"
    if not metagenome and names & set(_TISSUE_NAMES):
        return "organism or tissue"
    if names & set(_HOST_NAMES) or _HOST_BINOMIAL.match(new_row.get("host_species", "")):
        return "host-associated"
    if not attrs and all(_empty(v) for k, v in new_row.items() if k not in _ID_COLUMNS):
        return "no source metadata"
    return "environmental"


# --- R27 primer sequence from the primer name (2026-12-15, A2m) ---------------
# maps/primer_sequences.csv (scripts/faire_strict/build_primer_table.py):
# name -> sequence from our own corpus. Used when at least 2 studies give
# the winning sequence and it has >= 60% of the votes or >= 1.5x the
# runner-up; otherwise the name is ambiguous (515F: Caporaso vs Parada)
# and the sequence stays missing. The filled value is marked in extras.
_PRIMER_TABLE_FILE = Path(__file__).resolve().parent / "maps/primer_sequences.csv"
_PRIMER_OVERRIDES_FILE = Path(__file__).resolve().parent / "maps/primer_overrides.csv"


def _primer_name_key(name: str) -> str:
    key = re.sub(r"\bprimers?\b", "", name.strip().lower())
    return re.sub(r"[\s\-_.'’]", "", key)


def _load_primer_table() -> dict[tuple[str, str], str]:
    table: dict[tuple[str, str], str] = {}
    if not _PRIMER_TABLE_FILE.exists():
        return table
    with _PRIMER_TABLE_FILE.open(newline="") as handle:
        for r in csv.DictReader(handle):
            studies, total = int(r["studies"]), int(r["total"])
            runner_up = max((int(m) for m in re.findall(r"\((\d+)\)", r["others"])), default=0)
            if r.get("use", "").strip().lower() == "no":
                continue
            if studies >= 2 and (studies / total >= 0.6 or studies >= 1.5 * runner_up):
                table[(r["name_key"], r["direction"])] = r["sequence"]
    # Decided by hand (maps/primer_overrides.csv, one row per decision with
    # its reason): wins over the corpus vote.
    if _PRIMER_OVERRIDES_FILE.exists():
        with _PRIMER_OVERRIDES_FILE.open(newline="") as handle:
            for r in csv.DictReader(handle):
                table[(r["name_key"], r["direction"])] = r["sequence"]
    return table


_PRIMER_TABLE = _load_primer_table()


def fill_primer_sequences(new_row: dict[str, str], extras: dict[str, str], log: Log) -> None:
    for direction, name_col, seq_col in (("forward", "pcr_primer_name_forward", "pcr_primer_forward"),
                                         ("reverse", "pcr_primer_name_reverse", "pcr_primer_reverse")):
        if not _empty(new_row.get(seq_col, "")) or seq_col not in new_row:
            continue
        names = [n for n in _split_items(new_row.get(name_col, "")) if not _empty(n) and not n.lower().startswith("other:")]
        seqs = [_PRIMER_TABLE.get((_primer_name_key(n), direction)) for n in names]
        if names and all(seqs):
            new_row[seq_col] = LIST_SEPARATOR.join(dict.fromkeys(seqs))
            extras[f"{seq_col}__from_name_table"] = "1"
            for n, s in zip(names, seqs):
                log.change("projectMetadata", seq_col, "R27_primer_sequence_from_name", n, s)


# --- R28 assay_type when the study gives none (2026-12-15, A2m) ---------------
# a) a target gene means a PCR assay over a marker: metabarcoding.
# b) else the study's own runs (x_library_strategy from the export, ENA/SRA
#    library_strategy/library_source, run counts): AMPLICON ->
#    metabarcoding; WGS/WGA/WCS of METAGENOMIC -> shotgun metagenomics;
#    RNA-Seq of METATRANSCRIPTOMIC -> metatranscriptomics; WGS of GENOMIC
#    -> whole genome sequencing. Every kind with at least 10% of the runs
#    is listed. Other strategies leave it missing.
LIBRARY_FIELD = "x_library_strategy"
_LIBRARY_ASSAY = (
    (re.compile(r"^AMPLICON\b"), "metabarcoding"),
    (re.compile(r"^(WGS|WGA|WCS|WXS)/METAGENOMIC"), "other: shotgun metagenomics"),
    (re.compile(r"^(WGS|WGA|WCS)/VIRAL RNA"), "other: shotgun metagenomics"),
    (re.compile(r"^RNA-SEQ/METATRANSCRIPTOMIC"), "other: metatranscriptomics"),
    (re.compile(r"^(WGS|WGA|WCS)/GENOMIC"), "other: whole genome sequencing"),
    (re.compile(r"^RNA-SEQ/TRANSCRIPTOMIC"), "other: transcriptomics"),
)


# --- R36 bare "16S rRNA" -> prokaryote when the study confirms it (2026-12-19) --
# 670 studies wrote just "16S rRNA", which FAIRe splits into SSU prokaryote
# and LSU mitochondria, so it stayed "other:" and got no taxa default. It is
# prokaryote when the target subfragment names a hypervariable region (V1-V9)
# or the forward/reverse primer is a known prokaryote 16S primer; never when
# the study also targets an animal marker (COI, 12S, CytB, mitochondrial 16S).
_BARE_16S = re.compile(r"^other:\s*(bacterial |prokaryotic |archaeal )?16S( rRNA)?( gene)?$", re.I)
_EXPLICIT_PROK_16S = re.compile(r"^other:\s*(bacterial|prokaryotic|archaeal) 16S", re.I)
_V_REGION = re.compile(r"\bV[1-9]\b", re.I)
# E. coli positions of the common prokaryote 16S primers (27F, 341F, 515F,
# 806R, 1492R ...), as a whole number inside the name; animal 16S primers
# (16Sar/16Sbr, MiFish, Fish16S, Ac16S, L2513/H2714 ...) never use these.
_PROK_16S_PRIMER = re.compile(
    r"(?<!\d)(21|27|28|338|341|357|515|518|519|533|563|784|785|799|806|907|926|956|968|1046|1061|1391|1492)(?!\d)"
    r"|bakt_|s-d-bact|s-d-arch", re.I)
_ANIMAL_PRIMER = re.compile(r"fish|12s|16sa|16sb|ac16s|vert|coi|mito|tele|elas|mamm|amph|rept|moll|crust|insect", re.I)
_ANIMAL_MARKERS = ("COI", "12S rRNA (SSU mitochondria)", "CytB", "16S rRNA (LSU mitochondria)")


def fix_bare_16s(new_row: dict[str, str], extras: dict[str, str], log: Log) -> None:
    genes = _split_items(new_row.get("target_gene", ""))
    if not any(_BARE_16S.match(g) for g in genes) or any(g in _ANIMAL_MARKERS for g in genes):
        return
    primers = " ".join(new_row.get(c, "") for c in ("pcr_primer_name_forward", "pcr_primer_name_reverse"))
    explicit = any(_EXPLICIT_PROK_16S.match(g) for g in genes)
    if _ANIMAL_PRIMER.search(primers):
        return
    if not (explicit or _V_REGION.search(new_row.get("target_subfragment", "")) or _PROK_16S_PRIMER.search(primers)):
        return
    new_genes = list(dict.fromkeys("16S rRNA (SSU prokaryote)" if _BARE_16S.match(g) else g for g in genes))
    before = new_row["target_gene"]
    new_row["target_gene"] = LIST_SEPARATOR.join(new_genes)
    extras["target_gene__bare_16s_resolved"] = before
    log.change("projectMetadata", "target_gene", "R36_bare_16s_to_prokaryote", before, new_row["target_gene"])


def fill_assay_type(raw_row: dict[str, str], new_row: dict[str, str], log: Log) -> None:
    if "assay_type" not in new_row or not _empty(new_row.get("assay_type", "")):
        return
    genes = [g for g in _split_items(new_row.get("target_gene", "")) if not _empty(g)]
    if genes:
        new_row["assay_type"] = "metabarcoding"
        log.change("projectMetadata", "assay_type", "R28a_assay_type_from_target_gene", "(empty)", "metabarcoding")
        return
    parts = []
    for item in _split_items(raw_row.get(LIBRARY_FIELD, "")):
        m = re.match(r"^(.*?)\s*\((\d+)\)$", item)
        if m:
            parts.append((m.group(1).strip().upper(), int(m.group(2))))
    total = sum(n for _, n in parts)
    kinds: list[str] = []
    for strategy, n in parts:
        if total and n / total < 0.1:
            continue
        for pattern, kind in _LIBRARY_ASSAY:
            if pattern.match(strategy) and kind not in kinds:
                kinds.append(kind)
    if kinds:
        new_row["assay_type"] = LIST_SEPARATOR.join(kinds)
        log.change("projectMetadata", "assay_type", "R28b_assay_type_from_library_strategy", "(empty)", new_row["assay_type"])


# --- R30 depth (user decision 2026-12-15, A2o) --------------------------------
# a) A sampling depth under an attribute name the mapping does not know
#    (sd_depth_m, depth_sample, sampling depth, depth_metre ...): one number
#    or a range, in metres (a bare number or "m"; other units left alone).
# b) Depth does not apply to an isolate or strain or to an organism/tissue
#    sample: an empty depth becomes "not applicable" (the sample kind says
#    why).
# c) A water sample whose medium, local scale, label or attributes say
#    "surface" (surface seawater, sea surface, surface layer, SRF) and give
#    no depth: 0 m, marked in extras (depth__from_surface_wording). Water
#    samples with no such wording keep an empty depth: "surface" is not
#    assumed (38,441 of 39,267 such samples had no hint at all).
_DEPTH_NAMES = ("sd_depth_m", "depth_sample", "sampling depth", "sampling_depth", "depth_metre", "depth_meters",
                "depth_m", "sample depth", "sample_depth", "depth (m)", "collection depth")
_DEPTH_VALUE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:(?:-|–|to)\s*(\d+(?:\.\d+)?))?\s*(m|meters?|metres?)?\s*$", re.I)
_SURFACE = re.compile(r"\bsurface (sea)?water|\bsea surface\b|\bocean surface\b|\bsurface layer\b|\bsurface sample|\bsrf\b|"
                      r"\bsurface water\b", re.I)
_WATER_MEDIUM = re.compile(r"water|seawater|brine", re.I)
DEPTH_COLS = ("minimumDepthInMeters", "maximumDepthInMeters")


def fill_depth_before(row: dict[str, str], attrs: dict[str, str], extras: dict[str, str], log: Log) -> None:
    """R30a and R30c, on the original row before correction."""
    if not all(_empty(row.get(c, "")) for c in DEPTH_COLS) or not all(c in row for c in DEPTH_COLS):
        return
    for name in _DEPTH_NAMES:
        m = _DEPTH_VALUE.match(attrs.get(name, ""))
        if m:
            low, high = m.group(1), m.group(2) or m.group(1)
            row["minimumDepthInMeters"], row["maximumDepthInMeters"] = low, high
            for c in DEPTH_COLS:
                log.change("sampleMetadata", c, "R30a_depth_from_unmapped_attribute", f"({name})", "(source_unmapped)")
            return
    medium = row.get("env_medium", "")
    text = " ".join([medium, row.get("env_" + "local_scale", ""), row.get("samp_category", ""),
                     attrs.get("sample_name", ""), attrs.get("title", "")])
    if _WATER_MEDIUM.search(medium) and "sediment" not in medium.lower() and _SURFACE.search(text):
        row["minimumDepthInMeters"] = row["maximumDepthInMeters"] = "0"
        extras["depth__from_surface_wording"] = "1"
        for c in DEPTH_COLS:
            log.change("sampleMetadata", c, "R30c_surface_wording_depth_0", "(empty)", "0")


def depth_not_applicable(new_row: dict[str, str], kind: str, log: Log) -> None:
    """R30b, after the sample kind is known."""
    if kind not in ("isolate or strain", "organism or tissue"):
        return
    for c in DEPTH_COLS:
        if c in new_row and _empty(new_row[c]):
            new_row[c] = "not applicable"
            log.change("sampleMetadata", c, "R30b_depth_not_applicable_for_kind", "(empty)", f"not applicable ({kind})")


# --- R31 / R32 broad scale (user decision 2026-12-15, A2o) --------------------
# maps/envo_level_maps.csv, labels checked against ENVO when the export
# starts (same guard as envo_patterns.csv).
# R31: an ENVO feature or material given as env_broad_scale (coral reef,
#      ocean, seawater, lake ...) -> the biome it belongs to; the original
#      stays in extras (env_broad_scale__original).
# R32: env_broad_scale empty, env_medium one of a list of clear media
#      (seawater, marine sediment, lake water ...) -> a default biome,
#      marked in extras (env_broad_scale__default_from_medium = the medium).
#      Not for isolates, organism/tissue samples or controls.
_LEVEL_MAP_FILE = Path(__file__).resolve().parent / "maps/envo_level_maps.csv"
_LEVEL_MAPS: dict[str, dict[str, str]] | None = None
_TERM_CURIE = re.compile(r"\[(ENVO:\d+)\]\s*$")


def _level_maps() -> dict[str, dict[str, str]]:
    """{rule: {from curie: "label [ENVO:id]" of the biome}}"""
    global _LEVEL_MAPS
    if _LEVEL_MAPS is None:
        envo = _envo()
        maps: dict[str, dict[str, str]] = {}
        bad = []
        with _LEVEL_MAP_FILE.open(newline="") as handle:
            for r in csv.DictReader(handle):
                ids = []
                for label in (r["from_label"], r["to_label"]):
                    hits = [c for c in envo.by_label.get(normalise_label(label), []) if not envo.terms[c].deprecated]
                    ids.append(hits[0] if len(hits) == 1 else None)
                    if len(hits) != 1:
                        bad.append(label)
                if None not in ids:
                    to = envo.terms[ids[1]]
                    maps.setdefault(r["rule"], {})[ids[0]] = f"{to.label} [{to.curie}]"
        if bad:
            raise ValueError("maps/envo_level_maps.csv labels that are not one live ENVO term: " + "; ".join(bad))
        _LEVEL_MAPS = maps
    return _LEVEL_MAPS


def _fix_local_scale(new_row: dict[str, str], extras: dict[str, str], log: Log) -> None:
    """R31b: a biome or material given as env_local_scale (marine pelagic
    biome, ocean water, marine sediment ...) -> its feature (marine pelagic
    zone, ocean, sea floor ...); the original stays in extras."""
    col = "env_" + "local_scale"
    local_map = _level_maps().get("local_from_biome", {})
    if col not in new_row or not local_map:
        return
    out = []
    for item in _split_items(new_row[col]):
        m = _TERM_CURIE.search(item)
        if m and m.group(1) in local_map and not item.lower().startswith("other:"):
            new = local_map[m.group(1)]
            log.change("sampleMetadata", col, "R31b_local_biome_or_material_to_feature", item, new)
            extras.setdefault(f"{col}__original", new_row[col])
            item = new
        if item not in out:
            out.append(item)
    new_row[col] = LIST_SEPARATOR.join(out)


def fix_broad_scale(new_row: dict[str, str], kind: str, extras: dict[str, str], log: Log) -> None:
    col = "env_broad_scale"
    if col not in new_row:
        return
    envo, maps = _envo(), _level_maps()
    items = _split_items(new_row[col])
    out = []
    for item in items:
        m = _TERM_CURIE.search(item)
        if m and not envo.in_branch(m.group(1), ENVO_BRANCH[col]) and m.group(1) in maps.get("broad_from_feature", {}):
            new = maps["broad_from_feature"][m.group(1)]
            log.change("sampleMetadata", col, "R31_broad_feature_to_biome", item, new)
            extras.setdefault(f"{col}__original", new_row[col])
            item = new
        if item not in out:
            out.append(item)
    new_row[col] = LIST_SEPARATOR.join(out)
    _fix_local_scale(new_row, extras, log)
    if not _empty(new_row[col]):
        return
    if kind in ("isolate or strain", "organism or tissue", "control"):
        # R32b (user decision 2026-12-15): no environment to name, so the
        # sample kind, as "other: <kind>", instead of missing.
        new_row[col] = f"other: {kind}"
        log.change("sampleMetadata", col, "R32b_other_sample_kind", "(empty)", new_row[col])
        return
    biomes, media = [], []
    for item in _split_items(new_row.get("env_medium", "")):
        m = _TERM_CURIE.search(item)
        biome = maps.get("broad_from_medium", {}).get(m.group(1)) if m else None
        if biome:
            media.append(item)
            if biome not in biomes:
                biomes.append(biome)
    if biomes:
        new_row[col] = LIST_SEPARATOR.join(biomes)
        extras[f"{col}__default_from_medium"] = LIST_SEPARATOR.join(media)
        log.change("sampleMetadata", col, "R32_broad_default_from_medium", LIST_SEPARATOR.join(media), new_row[col])
        return
    # R33: still empty -> the study's reviewed value (maps/study_env_curation.csv,
    # one row per study with its reason; largest studies first, 2026-12-15).
    for sid in new_row.get("internal_study_id", "").split("|"):
        term = _study_curation().get((sid.strip(), col))
        if term:
            new_row[col] = term
            extras[f"{col}__study_curation"] = sid.strip()
            log.change("sampleMetadata", col, "R33_study_curation", sid.strip(), term)
            return


_STUDY_CURATION_FILE = Path(__file__).resolve().parent / "maps/study_env_curation.csv"
_STUDY_CURATION: dict[tuple[str, str], str] | None = None


def _study_curation() -> dict[tuple[str, str], str]:
    global _STUDY_CURATION
    if _STUDY_CURATION is None:
        envo, cur, bad = _envo(), {}, []
        with _STUDY_CURATION_FILE.open(newline="") as handle:
            for r in csv.DictReader(handle):
                hits = [c for c in envo.by_label.get(normalise_label(r["envo_label"]), []) if not envo.terms[c].deprecated]
                if len(hits) != 1:
                    bad.append(r["envo_label"])
                    continue
                cur[(r["study_id"], r["column"])] = f"{envo.terms[hits[0]].label} [{hits[0]}]"
        if bad:
            raise ValueError("maps/study_env_curation.csv labels that are not one live ENVO term: " + "; ".join(bad))
        _STUDY_CURATION = cur
    return _STUDY_CURATION


# --- R29 targetTaxonomicAssay (user decision 2026-12-15, A2n) -----------------
# a) Drop BioSample organism names that are not a target taxon: NCBI's
#    "... metagenome" labels (extraction/taxonomic_assay.py copies every
#    sample's organism into this field).
# b) A study with an assay_type and no PCR assay (shotgun, isolate,
#    transcriptome) has no target taxon: the field is cleared.
# c) Still empty in a PCR study: a default from the marker, marked in
#    extras (targetTaxonomicAssay__default_from_marker = the marker used)
#    and in changes_projectMetadata.csv, so it is never mistaken for what
#    the paper says. Only markers with one clear group; the unresolved
#    "other: 16S rRNA" and functional genes get no default.
_MARKER_DEFAULT_TAXA = {
    "16S rRNA (SSU prokaryote)": ("Bacteria", "Archaea"),
    "23S rRNA (LSU prokaryote)": ("Bacteria", "Archaea"),
    "18S rRNA (SSU eukaryote)": ("Eukaryota",),
    "28S rRNA (LSU eukaryote)": ("Eukaryota",),
    "ITS": ("Fungi",),
    "COI": ("Metazoa",),
    "12S rRNA (SSU mitochondria)": ("Vertebrata",),
    "16S rRNA (LSU mitochondria)": ("Metazoa",),
    "CytB": ("Vertebrata",),
}
_METAGENOME_ORGANISM = re.compile(r"metagenome$", re.I)
TAXA_DEFAULT_FLAG = "targetTaxonomicAssay__default_from_marker"


def fix_target_taxa(new_row: dict[str, str], extras: dict[str, str], log: Log) -> None:
    col = "targetTaxonomicAssay"
    if col not in new_row:
        return
    items = _split_items(new_row[col])
    kept = [i for i in items if not _METAGENOME_ORGANISM.search(i)]
    if len(kept) < len(items):
        for i in items:
            if i not in kept:
                log.change("projectMetadata", col, "R29a_drop_metagenome_organism", i, "(removed)")
        new_row[col] = LIST_SEPARATOR.join(kept)
    assay = _split_items(new_row.get("assay_type", ""))
    pcr_assay = any(a in ("metabarcoding", "targeted") for a in assay) or new_row.get("pcr_0_1") == "1"
    if assay and not any(_empty(a) for a in assay) and not pcr_assay:
        if new_row[col]:
            log.change("projectMetadata", col, "R29b_no_pcr_assay_cleared", new_row[col], "(empty)")
        new_row[col] = ""
        return
    if not pcr_assay or not _empty(new_row[col]):
        return
    genes = [g for g in _split_items(new_row.get("target_gene", "")) if not _empty(g)]
    if not genes or not all(g in _MARKER_DEFAULT_TAXA for g in genes):
        return
    taxa = list(dict.fromkeys(t for g in genes for t in _MARKER_DEFAULT_TAXA[g]))
    new_row[col] = LIST_SEPARATOR.join(taxa)
    extras[TAXA_DEFAULT_FLAG] = LIST_SEPARATOR.join(genes)
    log.change("projectMetadata", col, "R29c_default_from_marker", LIST_SEPARATOR.join(genes), new_row[col])


# --- R18 durations -> ISO 8601 (fixed format PnYnMnWnDTnHnMnS) ----------------
# "24 h" -> PT24H, "4 weeks" -> P4W, "4-10 days" -> P4D/10D (range style of
# FAIRe's own example "P1W/4W"; date units only). Anything vaguer
# ("overnight", "until extraction", "up to 2 months") -> D0.
_ISO_DURATION = re.compile(r"^P(?!$)(\d+(\.\d+)?Y)?(\d+(\.\d+)?M)?(\d+(\.\d+)?W)?(\d+(\.\d+)?D)?(T(?=\d)(\d+(\.\d+)?H)?(\d+(\.\d+)?M)?(\d+(\.\d+)?S)?)?(/.+)?$")
_DURATION_UNITS = {
    "h": ("T", "H"), "hr": ("T", "H"), "hrs": ("T", "H"), "hour": ("T", "H"), "hours": ("T", "H"),
    "min": ("T", "M"), "mins": ("T", "M"), "minute": ("T", "M"), "minutes": ("T", "M"),
    "s": ("T", "S"), "sec": ("T", "S"), "secs": ("T", "S"), "second": ("T", "S"), "seconds": ("T", "S"),
    "d": ("", "D"), "day": ("", "D"), "days": ("", "D"),
    "wk": ("", "W"), "wks": ("", "W"), "week": ("", "W"), "weeks": ("", "W"),
    "month": ("", "M"), "months": ("", "M"), "mo": ("", "M"),
    "y": ("", "Y"), "yr": ("", "Y"), "yrs": ("", "Y"), "year": ("", "Y"), "years": ("", "Y"),
}
_NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_DURATION_RE = re.compile(r"^(?:for )?(\d+(?:\.\d+)?|[a-z]+)(?:\s*-\s*(\d+(?:\.\d+)?))?\s*([a-z]+)$")


def _iso_duration(item: str) -> str | None:
    text = _normalise_number_text(item).lower().rstrip(".")
    match = _DURATION_RE.match(text)
    if not match:
        return None
    low, high, unit = match.groups()
    low = _NUMBER_WORDS.get(low, low)
    if not re.fullmatch(r"\d+(\.\d+)?", low) or unit not in _DURATION_UNITS:
        return None
    t, letter = _DURATION_UNITS[unit]
    if high:
        return None if t else f"P{low}{letter}/{high}{letter}"
    return f"P{t}{low}{letter}"


def _template_order() -> dict[str, list[str]]:
    wb = openpyxl.load_workbook(FULL_TEMPLATE, read_only=True, data_only=True)
    order: dict[str, list[str]] = {}
    ws = wb["projectMetadata"]
    ws.reset_dimensions()
    order["projectMetadata"] = [r[2] for r in list(ws.iter_rows(values_only=True))[1:] if r[2]]
    for table in ("sampleMetadata", "experimentRunMetadata"):
        ws = wb[table]
        ws.reset_dimensions()
        rows = list(ws.iter_rows(values_only=True))
        order[table] = [c for c in rows[2] if c]
    return order


# R22: a whole cell that is one number word, in an integer field.
_INTEGER_WORDS = _NUMBER_WORDS
# R22b: replicate counts written as multiplicity words (only *_rep fields:
# "triplicate" in pcr_cycles is a misplaced value, not a cycle count).
_REPLICATE_WORDS = {
    "duplicate": "2", "duplicates": "2", "triplicate": "3", "triplicates": "3",
    "quadruplicate": "4", "quadruplicates": "4", "quintuplicate": "5", "quintuplicates": "5",
}


# R24: host_life_stage -> UBERON life cycle stage, FAIRe's example format
# "juvenile stage [UBERON_0034919]". IDs and labels checked against UBERON
# release 2026-11-05 via OLS (reference/ontologies/uberon_ols/).
_LIFE_STAGE = {
    "adult": "post-juvenile adult stage [UBERON_0000113]",
    "adult stage": "post-juvenile adult stage [UBERON_0000113]",
    "juvenile": "juvenile stage [UBERON_0034919]",
    "juveniles": "juvenile stage [UBERON_0034919]",
    "juvenile stage": "juvenile stage [UBERON_0034919]",
    "larva": "larval stage [UBERON_0000069]",
    "larvae": "larval stage [UBERON_0000069]",
    "larval": "larval stage [UBERON_0000069]",
    "larval stage": "larval stage [UBERON_0000069]",
}
_TERM_LABEL_ID = re.compile(r"^.+ \[[A-Za-z]+[_:]\d+\]$")

# R23: bibliographicCitation is typed DOI (example "DOI: 10.1111/mec.15382").
_DOI = re.compile(r"10\.\d{4,9}/[^\s|\"<>]+")


def _citation_doi(value: str) -> str | None:
    dois = {d.rstrip(".,;)]") for d in _DOI.findall(value)}
    return f"DOI: {dois.pop()}" if len(dois) == 1 else None


def _correct_item(term: Term, item: str) -> tuple[str, str]:
    """(new item, rule id) for one list item of a FAIRe column."""
    # R03 missing values
    if item in MISSING_VALUE_TERMS:
        return item, "keep"
    low = item.lower().strip()
    if low in MISSING_VALUE_TERMS:
        return low, "R03_missing_value_case"
    if low in _MISSING_ALIASES:
        return _MISSING_ALIASES[low], "R03_missing_value_alias"

    # User decisions 2026-11-10 (correct_to_faire.md, D1/D2).
    if term.name == "checkls_ver" and item == "1.0.2":
        return item, "keep"  # D1: the real checklist version, kept as text
    if term.name == "lib_layout" and low == "no files":
        return "none", "R12_lib_layout_no_files"  # D2

    t = term.term_type
    if t in ("controlled vocabulary", "numeric or controlled vocabulary"):
        if item in term.vocabulary:
            return item, "keep"
        other = re.fullmatch(r"other\s*:\s*(.+)", item, flags=re.IGNORECASE | re.DOTALL)
        if other:
            return f"other: {other.group(1).strip()}", "R06_other_format"
        by_case = {v.lower(): v for v in term.vocabulary}
        if low in by_case:
            return by_case[low], "R06_vocab_case"
        if term.name == "platform":
            mapped = _map_platform(item)
            if mapped:
                return mapped, "R08_platform_keyword"
        if term.name.endswith("_unit"):
            unit = _canonical_unit(item, term.vocabulary)
            if unit:
                return unit, "R14b_unit_spelling"
        mapped = _VOCAB_MAPS.get(term.name, {}).get(low)
        if mapped:
            return mapped, f"R09_vocab_map_{term.name}"
        phrase = _map_phrase(term.name, item)
        if phrase:
            return phrase
        if t.startswith("numeric"):
            if is_number(item):
                return item, "keep"
            number = _number_with_standard_unit(term, item)
            if number is not None:
                return number, "R05_strip_standard_unit"
        return f"other: {item}", "R07_unmapped_other"
    if t in ("numeric", "integer"):
        if is_number(item, integer=(t == "integer")):
            return item, "keep"
        cleaned = _normalise_number_text(item)
        if cleaned != item and is_number(cleaned, integer=(t == "integer")):
            return cleaned, "R05_number_characters"
        number = _number_with_standard_unit(term, item)
        if number is not None and is_number(number, integer=(t == "integer")):
            return number, "R05_strip_standard_unit"
        if t == "integer":
            word = low.removeprefix("in ").strip()
            if word in _INTEGER_WORDS:
                return _INTEGER_WORDS[word], "R22_integer_number_word"
            if term.name.endswith("_rep") and word in _REPLICATE_WORDS:
                return _REPLICATE_WORDS[word], "R22b_replicate_word"
        if term.name == "size_frac":
            typo = _SIZE_FRAC_MICROMOLAR.match(_normalise_number_text(item))
            if typo:
                low, high = typo.group(1), typo.group(2)
                return (f"{low}-{high}" if high else low), "R05b_size_frac_micromolar_typo"
        return f"other: {item}", "R07_unmapped_other"
    if t == "Boolean":
        if item in ("0", "1"):
            return item, "keep"
        if low in _BOOLEAN_WORDS:
            return _BOOLEAN_WORDS[low], "R10_boolean_words"
        return f"other: {item}", "R07_unmapped_other"
    if t == "fixed format" and term.fixed_format == "PnYnMnWnDTnHnMnS":
        if _ISO_DURATION.match(item):
            return item, "keep"
        iso = _iso_duration(item)
        if iso:
            return iso, "R18_iso_duration"
        return f"other: {item}", "R07_unmapped_other"
    if t == "fixed format" and term.fixed_format == "termLabel [termID]":
        if _TERM_LABEL_ID.match(item):
            return item, "keep"
        if term.name == "host_life_stage" and low in _LIFE_STAGE:
            return _LIFE_STAGE[low], "R24_host_life_stage_uberon"
        return f"other: {item}", "R07_unmapped_other"
    return item, "keep"  # free text, other fixed formats


_ENVO = None
_OBI = None


def _obi():
    global _OBI
    if _OBI is None:
        _OBI = load_obi_sequencers()
    return _OBI


def _correct_instrument_item(term: Term, item: str) -> tuple[str, str]:
    """R20: OBI sequencer name and id where OBI lists the instrument."""
    if _is_missing_item(item) or item.lower().startswith("other:"):
        return _correct_item(term, item)
    if item.lower() == "unspecified":  # SRA instrument_model 'unspecified'
        return "missing: not provided", "R20d_instrument_unspecified"
    resolved = resolve_instrument(_obi(), item)
    if resolved:
        return resolved
    if item.startswith("(+") and item.endswith("omitted)"):
        return f"other: {item}", "R07_unmapped_other"  # our elision marker
    return item, "R20c_instrument_not_in_obi"


def _envo():
    global _ENVO
    if _ENVO is None:
        _ENVO = load_envo()
    return _ENVO


def _is_missing_item(item: str) -> bool:
    low = item.lower().strip()
    return item in MISSING_VALUE_TERMS or low in MISSING_VALUE_TERMS or low in _MISSING_ALIASES


def _correct_envo_cell(table: str, term: Term, value: str, log: Log, extras: dict[str, str]) -> str:
    """R19: env_* -> "label [ENVO:id]" (ontology.py). Missing-value items
    go through the usual R03 rules; runs of other items go to the ENVO
    resolver, which pairs a label with the ID item that follows it."""
    envo = _envo()
    tokens = _split_items(value)
    results: list[tuple[str, str, str]] = []
    run: list[str] = []
    for token in [*tokens, None]:
        if token is None or _is_missing_item(token) or token.lower().startswith("other:"):
            if run:
                results.extend(resolve_envo_tokens(envo, run, term.name))
                run = []
            if token is not None:
                new_item, rule = _correct_item(term, token)
                results.append((token, new_item, rule))
        else:
            run.append(token)
    new_items: list[str] = []
    root = ENVO_BRANCH[term.name]
    for original, new_item, rule in results:
        if rule != "keep":
            log.change(table, term.name, rule, original, new_item)
        if new_item.startswith("other: ") and not original.lower().startswith("other"):
            log.other[(table, term.name, original)] += 1
        elif new_item.endswith("]") and "[ENVO:" in new_item:
            curie = new_item.rsplit("[", 1)[1][:-1]
            if not envo.in_branch(curie, root):
                message = f"F02 ENVO term outside FAIRe's recommended class ({envo.terms[root].label} [{root}])"
                log.flags[(table, term.name, message, new_item)] += 1
        if new_item not in new_items:
            new_items.append(new_item)
    new_value = LIST_SEPARATOR.join(new_items)
    if new_value != value:
        extras[f"{term.name}__original"] = value
    return new_value


# --- R34 method keywords / R35 numbers in text (2026-12-15, A2q) --------------
# R34: lysis method, separation method and filter material written as text
# ("bead beating (stainless steel beads, TissueLyser II)", "Supor
# (polyethersulfone) membrane", "AMPure XP purification") -> every FAIRe
# category whose keywords appear (maps/method_keywords.csv, one row per
# category with the FAIRe definition it follows). Only after the exact
# phrase map (R13) found nothing; the original text stays in extras
# (<column>__original). PVDF/Durapore and named kits with no stated method
# stay other.
# R35: a filter diameter written with its unit ("47 mm diameter") -> the
# number (FAIRe's unit for filter_diameter is mm).
_METHOD_FILE = Path(__file__).resolve().parent / "maps/method_keywords.csv"


def _load_method_keywords() -> dict[str, list[tuple[re.Pattern, str]]]:
    out: dict[str, list[tuple[re.Pattern, str]]] = collections.defaultdict(list)
    with _METHOD_FILE.open(newline="") as handle:
        for r in csv.DictReader(handle):
            out[r["column"]].append((re.compile(r["pattern"], re.I), r["faire_value"]))
    return out


_METHOD_KEYWORDS = _load_method_keywords()
_DIAMETER_MM = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[-‐‑ ]?\s*mm\b[-‐ ]*(?:diameter)?\s*$", re.I)


_METHOD_MAX_WORDS = 12  # longer text is a pasted sentence (often PCR or library clean-up): stays other
_NOT_IN_FAIRE_FILTER = re.compile(r"pvdf|polyvinylidene|durapore", re.I)  # PVDF is not in FAIRe's list


def _method_keywords(column: str, item: str) -> list[str]:
    if len(item.split()) > _METHOD_MAX_WORDS:
        return []
    if column == "filter_material" and _NOT_IN_FAIRE_FILTER.search(item):
        return []
    return [value for pattern, value in _METHOD_KEYWORDS.get(column, ()) if pattern.search(item)]


def _plain_number(column: str, item: str) -> list[str]:
    if column == "filter_diameter":
        m = _DIAMETER_MM.match(item)
        if m:
            return [m.group(1)]
    return []


def _split_items(value: str) -> list[str]:
    return [p.strip() for p in value.split("|") if p.strip()]


def correct_cell(
    table: str, term: Term, value: str, log: Log, extras: dict[str, str], row: dict[str, str] | None = None
) -> str:
    if not value:
        if table == "sampleMetadata" and term.name == "samp_category":
            return _category_from_label("", log)
        return value
    if table == "projectMetadata" and term.name in _EVIDENCE_BOOLEAN_COLUMNS:
        flag, _, evidence = value.partition("|")
        flag, evidence = flag.strip(), evidence.strip()
        if flag in ("0", "1") and evidence:
            extras[f"{term.name}__evidence"] = evidence
            new = flag
            rule = "R04_split_boolean_evidence"
            if flag == "0" and evidence == _NO_MENTION_EVIDENCE:
                new, rule = _NO_MENTION_VALUE, "R04_no_mention_is_missing"
            log.change(table, term.name, rule, value, new)
            return new
    if table == "projectMetadata" and term.name == "target_gene" and row is not None:
        new_items = []
        for item in _split_items(value):
            mapped = _target_gene_item(item, row)
            if mapped:
                new_item, rule = mapped
                log.change(table, term.name, rule, item, new_item)
                subregion = _ITS_SUBREGION.search(item)
                if subregion and rule == "R15_target_gene_name":
                    sub = f"ITS{subregion.group(1) or subregion.group(2)}"
                    existing = _split_items(row.get("target_subfragment", ""))
                    if sub not in existing:
                        row["target_subfragment"] = LIST_SEPARATOR.join([*existing, sub])
                        log.change(table, "target_subfragment", "R15d_its_subregion", "(from target_gene)", sub)
            else:
                new_item, rule = _correct_item(term, item)
                if rule != "keep":
                    log.change(table, term.name, rule, item, new_item)
                if rule == "R07_unmapped_other":
                    log.other[(table, term.name, item)] += 1
            if new_item not in new_items:
                new_items.append(new_item)
        new_value = LIST_SEPARATOR.join(new_items)
        if new_value != LIST_SEPARATOR.join(_split_items(value)):
            extras["target_gene__original"] = value
        return new_value
    if table == "projectMetadata" and term.name == "bibliographicCitation":
        if re.match(r"^(DOI: )?10\.\d{4,9}/\S+$", value):
            return value
        doi = _citation_doi(value)
        new = doi if doi else f"other: {value}"
        rule = "R23_citation_to_doi" if doi else "R07_unmapped_other"
        extras["bibliographicCitation__full_text"] = value
        log.change(table, term.name, rule, value, new)
        if not doi:
            log.other[(table, term.name, value)] += 1
        return new
    if table == "sampleMetadata" and term.name in ENVO_BRANCH:
        return _correct_envo_cell(table, term, value, log, extras)
    if table == "sampleMetadata" and term.name == "samp_category":
        # R11: our pipeline used samp_category as a sample-label log
        # (BioSample source_material_id / sample_name / title; see
        # sources/ncbi.py::_sample_category_from_title_or_name). Labels are
        # not FAIRe categories: move them to extras. What goes in the
        # field instead is decision D4 in correct_to_faire.md.
        kept, labels = [], []
        for item in _split_items(value):
            new_item, rule = _correct_item(term, item)
            (kept if rule != "R07_unmapped_other" else labels).append(new_item if rule != "R07_unmapped_other" else item)
        if labels:
            extras["samp_category__sample_label"] = LIST_SEPARATOR.join(labels)
            log.change(table, term.name, "R11_sample_label_to_extras", "(sample label)", "(see R16)")
        if kept:
            return LIST_SEPARATOR.join(dict.fromkeys(kept))
        return _category_from_label(LIST_SEPARATOR.join(labels), log)
    items = _split_items(value)
    new_items: list[str] = []
    for item in items:
        if term.name == "geo_loc_name" and not _is_missing_item(item) and not item.lower().startswith("other:"):
            resolved = resolve_geo(item)
            new_item, rule = resolved if resolved else (f"other: {item}", "R07_unmapped_other")
            if rule == "R21h_geo_historical_name":
                log.flags[(table, term.name, "F04 INSDC historical name kept (no single current name)", item)] += 1
        elif table == "projectMetadata" and term.name == "instrument":
            new_item, rule = _correct_instrument_item(term, item)
            if rule == "R20c_instrument_not_in_obi":
                log.flags[(table, term.name, "F03 instrument not in OBI's DNA sequencer list: name kept", item)] += 1
        else:
            new_item, rule = _correct_item(term, item)
        if rule == "R07_unmapped_other":
            # R34/R35: method keywords and plain numbers (2026-12-15, A2q)
            found = _method_keywords(term.name, item) or _plain_number(term.name, item)
            if found:
                extras.setdefault(f"{term.name}__original", value)
                for value_item in found:
                    log.change(table, term.name, "R34_method_keywords" if not is_number(value_item) else "R35_number_from_text",
                               item, value_item)
                    if value_item not in new_items:
                        new_items.append(value_item)
                continue
        if rule != "keep":
            log.change(table, term.name, rule, item, new_item)
        if rule == "R07_unmapped_other":
            log.other[(table, term.name, item)] += 1
        if new_item not in new_items:
            new_items.append(new_item)
    for check_column, check, message in _PLAUSIBILITY_FLAGS:
        if term.name == check_column:
            for new_item in new_items:
                if check(new_item):
                    log.flags[(table, term.name, message, new_item)] += 1
    new_value = LIST_SEPARATOR.join(new_items)
    joined_old = LIST_SEPARATOR.join(items)
    if len(new_items) < len(items):
        log.change(table, term.name, "R02_dedupe_after_mapping", joined_old, new_value)
    if value != joined_old and "|" in value:
        log.change(table, term.name, "R02_list_separator", "(any list)", "(' | ' separator)")
    return new_value


def process_table(
    table: str, src: Path, out: Path, terms: dict[str, Term], order: list[str], log: Log,
    studies: dict[str, dict[str, bool]],
) -> int:
    with (src / f"{table}.csv").open(newline="") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        added = _ADDED_COLUMNS.get(table, ())
        faire_cols = [c for c in order if (c in header or c in added) and c in terms]
        misplaced = [c for c in header if c in terms and c not in order]
        dropped = [c for c in header if c not in terms and c not in KEEP_EXTRA_COLUMNS]
        out_cols = [*[c for c in KEEP_EXTRA_COLUMNS if c in header], *faire_cols]
        keys = SIDECAR_KEYS[table]
        extra_cols: list[str] = list(keys)
        extra_rows: list[dict[str, str]] = []
        n = 0
        with (out / f"{table}.csv").open("w", newline="") as out_handle:
            writer = csv.DictWriter(out_handle, fieldnames=out_cols, extrasaction="ignore")
            writer.writeheader()
            for row in reader:
                n += 1
                extras: dict[str, str] = {}
                for col in dropped + misplaced:
                    if row.get(col):
                        extras[col] = row[col]
                attrs: dict[str, str] = {}
                if table == "sampleMetadata":
                    _apply_env_vars(row, log)
                    attrs = parse_source_unmapped(row.get(SOURCE_UNMAPPED, ""))
                    fill_from_source_unmapped(row, attrs, log)
                    fill_depth_before(row, attrs, extras, log)
                _split_unit_pairs(table, row, terms, log)
                new_row = {c: row.get(c, "") for c in out_cols if c in KEEP_EXTRA_COLUMNS}
                for col in faire_cols:
                    new_row[col] = correct_cell(table, terms[col], row.get(col, ""), log, extras, row)
                if table == "sampleMetadata":
                    extras[SAMPLE_KIND] = sample_kind(new_row, attrs)
                    log.kinds[extras[SAMPLE_KIND]] += 1
                    depth_not_applicable(new_row, extras[SAMPLE_KIND], log)
                    fix_broad_scale(new_row, extras[SAMPLE_KIND], extras, log)
                if table == "projectMetadata":
                    fill_primer_sequences(new_row, extras, log)
                    fix_bare_16s(new_row, extras, log)
                    fill_assay_type(row, new_row, log)
                    fix_target_taxa(new_row, extras, log)
                _fill_mandatory(table, new_row, terms, studies, extras.get("samp_category__sample_label", ""), log)
                if table == "projectMetadata":
                    studies[new_row.get("internal_study_id", "")] = _assay_flags(new_row)
                writer.writerow(new_row)
                if extras:
                    for col in extras:
                        if col not in extra_cols:
                            extra_cols.append(col)
                    extra_rows.append({**{k: row.get(k, "") for k in keys}, **extras})
    with (out / f"extras_{table}.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=extra_cols)
        writer.writeheader()
        writer.writerows(extra_rows)
    for col in dropped + misplaced:
        log.change(table, col, "R01_column_moved_to_extras", "(column)", f"extras_{table}.csv")
    print(
        f"{table}: {n} rows; {len(out_cols)} columns kept, {len(dropped)} non-FAIRe and "
        f"{len(misplaced)} misplaced column(s) moved to extras_{table}.csv ({len(extra_rows)} rows)",
        flush=True,
    )
    return n


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    if src.resolve() == out.resolve():
        sys.exit("Output directory must differ from the original export.")
    out.mkdir(parents=True, exist_ok=True)
    terms = load_checklist()
    order = _template_order()
    log = Log()
    studies: dict[str, dict[str, bool]] = {}  # internal_study_id -> assay flags, from projectMetadata
    for table in TABLES:
        process_table(table, src, out, terms, order[table], log, studies)
        with (out / f"changes_{table}.csv").open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["column", "rule", "original", "new", "cells"])
            for (column, rule, old, new), count in sorted(
                log.changes[table].items(), key=lambda kv: (kv[0][0], kv[0][1], -kv[1])
            ):
                writer.writerow([column, rule, old, new, count])
    with (out / "review_other.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["table", "column", "kind", "original", "cells"])
        for (table, column, item), count in sorted(log.other.items(), key=lambda kv: (kv[0][0], kv[0][1], -kv[1])):
            # phrase: a short value not in the FAIRe list (often a correct
            # "other:"); sentence: pasted method text, likely wrong field.
            kind = "phrase" if len(item.split()) <= _MAX_MAPPED_WORDS else "sentence"
            writer.writerow([table, column, kind, item, count])
    print(f"review_other.csv: {len(log.other)} distinct values written as 'other: ...'")
    with (out / "review_flags.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["table", "column", "flag", "value", "cells"])
        for (table, column, message, value), count in sorted(log.flags.items()):
            writer.writerow([table, column, message, value, count])
    print(f"review_flags.csv: {len(log.flags)} distinct values flagged for review")
    with (out / "sample_kinds.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["x_sample_kind", "samples"])
        writer.writerows(log.kinds.most_common())
    print("sample kinds:", dict(log.kinds.most_common()))


if __name__ == "__main__":
    main()
