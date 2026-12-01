#!/usr/bin/env python3
"""Validate one Codex result (or --all) against AGENTS.md. Standard library
only. Exit code 1 if any result has errors.

Usage: python3 validate_result.py results/<paper_id>.json
       python3 validate_result.py --all
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY_KINDS = {"amplicon", "shotgun_metagenome", "metatranscriptome", "isolate_or_culture", "qpcr_ddpcr",
               "other", "unclear"}
ASSAY_KEYS = ("target_gene", "target_subfragment", "pcr_primer_name_forward", "pcr_primer_name_reverse",
              "pcr_primer_forward", "pcr_primer_reverse", "pcr_primer_reference_forward",
              "pcr_primer_reference_reverse", "ampliconSize", "annealingTemp", "pcr_cycles")
FIELD_KEYS = ("neg_cont_0_1", "neg_cont_type", "pos_cont_0_1", "samp_collect_device", "size_frac",
              "filter_material", "samp_vol_we_dna_ext", "samp_store_temp", "samp_store_sol", "samp_store_dur",
              "nucl_acid_ext_kit", "nucl_acid_ext_lysis", "platform", "instrument", "seq_kit",
              "otu_seq_comp_appr", "otu_db")
SEQUENCE_RE = re.compile(r"^[ACGTRYSWKMBDHVNI]{10,60}(?: \| [ACGTRYSWKMBDHVNI]{10,60})*$")
NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?$")
MAX_QUOTE = 400
# Sanity checks on field content (added 2026-12-01 after a result whose
# fields from nucl_acid_ext_lysis on were shifted by one slot).
PLATFORM_RE = re.compile(r"^(Illumina|Ion Torrent|PacBio|Oxford Nanopore|454|Roche 454|Sanger|BGI|MGI|DNBSEQ|"
                         r"Element|Singular|Ultima)\b[^|]*$|^.+ \| .+$", re.I)
MODEL_WORDS_RE = re.compile(r"MiSeq|HiSeq|NovaSeq|NextSeq|iSeq|MiniSeq|GS FLX|\bPGM\b|\bS5\b|Sequel|MinION|"
                            r"GridION|PromethION|RS II|3730|3500", re.I)
NOT_INSTRUMENT_RE = re.compile(r"\bkit\b|reagent|chemistry|cycles|\bOTU|\bASV|%", re.I)
NOT_SEQ_KIT_RE = re.compile(r"\bOTU|\bASV|%|swarm|DADA|UPARSE|UNOISE|deblur|cluster", re.I)
NOT_LYSIS_RE = re.compile(r"^(Illumina|Ion Torrent|PacBio|Oxford Nanopore|454)$", re.I)
OTU_METHOD_RE = re.compile(r"OTU|ASV|ESV|ZOTU|%|DADA|deblur|swarm|UNOISE|UPARSE|cluster|denois|USEARCH|VSEARCH|"
                           r"CD-HIT|mothur|QIIME|exact sequence|oligotyp|MED\b|entropy decomposition|SymPortal|phylotype", re.I)
ODD_HYPHEN_RE = re.compile(r"[‐‑‒–—―]")
SPLIT_NAME_RE = re.compile(r"\d\s+[FRfr]$|^[A-Za-z]\s+[-‐]")


def squash(text: str) -> str:
    text = text.replace("\x00", "�")  # bundles before 2026-12-01 kept PDF NUL glyphs
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("′", "'").replace("‘", "'")
    text = re.sub(r"[‐-―]", "-", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


_LOOSE_DROP = re.compile(r"#+|(?<![\w.,])\d{1,4}(?![\w.,%°])")


def loose(text: str) -> str:
    """Second-tier match (2026-12-01): manuscript PDFs carry line numbers
    inside sentences ("... pe 250 152 platform") and section headings can
    split a sentence. Drop heading marks and bare 1-4 digit tokens from both
    sides; every number in the quote must still appear in the paper (the
    first-tier check or the value checks catch wrong numbers)."""
    return re.sub(r"\s+", " ", _LOOSE_DROP.sub(" ", text)).strip()


def compact(text: str) -> str:
    """Third tier: PDF text splits words with spaces ("a n d t h e",
    "prim - ers", "0.45μm" vs "0.45 μm"). Compare without whitespace and
    hyphens; letters, digits and symbols must still match in order."""
    return re.sub(r"[\s\-]+", "", loose(text))


def check_item(path: str, item, paper: str, errors: list[str]) -> None:
    if item is None:
        return
    if not isinstance(item, dict) or set(item) != {"value", "quote"}:
        errors.append(f"{path}: must be null or {{\"value\", \"quote\"}}")
        return
    value, quote = item["value"], item["quote"]
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path}.value: empty or not a string")
    quotes = quote if isinstance(quote, list) else [quote]
    if not quotes or not all(isinstance(q, str) and q.strip() for q in quotes):
        errors.append(f"{path}.quote: must be a non-empty string or a list of non-empty strings")
        return
    for q in quotes:
        if len(q) > MAX_QUOTE:
            errors.append(f"{path}.quote: longer than {MAX_QUOTE} characters")
        if "..." in q or "…" in q:
            errors.append(f"{path}.quote: no '...' inside a quote; give several quotes as a list instead")
        elif squash(q) not in paper and loose(squash(q)) not in loose(paper) and compact(squash(q)) not in compact(paper):
            errors.append(f"{path}.quote: not found verbatim in the paper file: {q[:80]!r}")


def validate(result_path: Path) -> list[str]:
    errors: list[str] = []
    try:
        data = json.loads(result_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return [f"cannot read JSON: {exc}"]
    pid = data.get("paper_id")
    if pid != result_path.stem:
        errors.append(f"paper_id {pid!r} does not match the file name {result_path.stem!r}")
    paper_file = HERE / "papers" / f"{result_path.stem}.md"
    if not paper_file.exists():
        return errors + [f"no paper file {paper_file.name}"]
    paper = squash(paper_file.read_text())
    if set(data) - {"paper_id", "study_kind", "assays", "fields", "notes"}:
        errors.append(f"unknown top-level keys: {sorted(set(data) - {'paper_id', 'study_kind', 'assays', 'fields', 'notes'})}")
    kind = data.get("study_kind")
    check_item("study_kind", kind, paper, errors)
    if not isinstance(kind, dict) or kind.get("value") not in STUDY_KINDS:
        errors.append(f"study_kind.value must be one of {sorted(STUDY_KINDS)}")
    assays = data.get("assays")
    if not isinstance(assays, list):
        errors.append("assays must be a list")
        assays = []
    if isinstance(kind, dict) and kind.get("value") in ("isolate_or_culture", "qpcr_ddpcr") and assays:
        errors.append("assays must be empty when study_kind is isolate_or_culture or qpcr_ddpcr")
    for i, assay in enumerate(assays):
        if not isinstance(assay, dict):
            errors.append(f"assays[{i}] must be an object")
            continue
        missing, extra = set(ASSAY_KEYS) - set(assay), set(assay) - set(ASSAY_KEYS)
        if missing:
            errors.append(f"assays[{i}] missing keys: {sorted(missing)}")
        if extra:
            errors.append(f"assays[{i}] unknown keys: {sorted(extra)}")
        for key in ASSAY_KEYS:
            item = assay.get(key)
            check_item(f"assays[{i}].{key}", item, paper, errors)
            if not isinstance(item, dict) or not isinstance(item.get("value"), str):
                continue
            value = item["value"].strip()
            if key in ("pcr_primer_forward", "pcr_primer_reverse") and not SEQUENCE_RE.match(value):
                errors.append(f"assays[{i}].{key}: sequence must be upper-case IUPAC letters, 10-60 long, no spaces")
            if key in ("pcr_primer_forward", "pcr_primer_reverse"):
                q = item["quote"] if isinstance(item["quote"], list) else [item["quote"]]
                letters = re.sub(r"[^A-Z]", "", " ".join(x for x in q if isinstance(x, str)).upper())
                for part in value.split(" | "):
                    if part.strip() and part.strip() not in letters:
                        errors.append(f"assays[{i}].{key}: sequence {part.strip()} is not in its own quote; "
                                      "quote the sentence that prints it")
            if key in ("ampliconSize", "annealingTemp", "pcr_cycles") and not NUMBER_RE.match(value):
                errors.append(f"assays[{i}].{key}: number only (or a range like 50-55)")
            if key == "target_subfragment" and re.search(r"\d{2,4}[FR]\b|primer", value):
                errors.append(f"assays[{i}].target_subfragment: looks like a primer name")
            if key in ("target_gene", "target_subfragment", "pcr_primer_name_forward", "pcr_primer_name_reverse"):
                if ODD_HYPHEN_RE.search(value):
                    errors.append(f"assays[{i}].{key}: use a plain hyphen '-' in the value (the quote keeps the original)")
                if SPLIT_NAME_RE.search(value):
                    errors.append(f"assays[{i}].{key}: remove the space PDF text put inside the name (\"27 F\" -> \"27F\")")
    fields = data.get("fields")
    if not isinstance(fields, dict):
        errors.append("fields must be an object")
        fields = {}
    missing, extra = set(FIELD_KEYS) - set(fields), set(fields) - set(FIELD_KEYS)
    if missing:
        errors.append(f"fields missing keys: {sorted(missing)}")
    if extra:
        errors.append(f"fields unknown keys: {sorted(extra)}")
    for key in FIELD_KEYS:
        item = fields.get(key)
        check_item(f"fields.{key}", item, paper, errors)
        if key in ("neg_cont_0_1", "pos_cont_0_1") and isinstance(item, dict) and item.get("value") not in ("0", "1"):
            errors.append(f"fields.{key}: value must be \"0\" or \"1\" (or the whole item null)")
        value = item.get("value") if isinstance(item, dict) and isinstance(item.get("value"), str) else None
        if value is None:
            continue
        if key == "platform" and (not PLATFORM_RE.match(value) or MODEL_WORDS_RE.search(value)):
            errors.append("fields.platform: technology/company only (\"Illumina\", \"Ion Torrent\", \"454\"); "
                          "the model goes in instrument. Check that fields are not shifted by one key")
        if key == "instrument" and NOT_INSTRUMENT_RE.search(value):
            errors.append("fields.instrument: looks like a kit or a clustering method, not an instrument model. "
                          "Check that fields are not shifted by one key")
        if key == "seq_kit" and NOT_SEQ_KIT_RE.search(value):
            errors.append("fields.seq_kit: looks like a clustering method (otu_seq_comp_appr), not a kit")
        if key == "nucl_acid_ext_lysis" and NOT_LYSIS_RE.match(value):
            errors.append("fields.nucl_acid_ext_lysis: a sequencing platform is not a lysis method")
        if key == "otu_seq_comp_appr" and not OTU_METHOD_RE.search(value):
            errors.append("fields.otu_seq_comp_appr: should name the clustering/denoising approach "
                          "(\"97% OTUs with ...\", \"DADA2 ASVs\"); a reference database goes in otu_db")
    if not isinstance(data.get("notes", ""), str):
        errors.append("notes must be a string")
    return errors


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    targets = sorted((HERE / "results").glob("*.json")) if sys.argv[1] == "--all" else [Path(sys.argv[1])]
    bad = 0
    for path in targets:
        errors = validate(path)
        if errors:
            bad += 1
            print(f"{path.name}: {len(errors)} error(s)")
            for e in errors:
                print(f"  - {e}")
        elif len(targets) == 1:
            print(f"{path.name}: OK")
    if sys.argv[1] == "--all":
        print(f"{len(targets) - bad} of {len(targets)} results valid")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
