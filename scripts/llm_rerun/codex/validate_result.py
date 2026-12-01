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


def squash(text: str) -> str:
    text = text.replace("\x00", "�")  # bundles before 2026-12-01 kept PDF NUL glyphs
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("′", "'").replace("‘", "'")
    text = re.sub(r"[‐-―]", "-", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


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
        if squash(q) not in paper:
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
            if key in ("ampliconSize", "annealingTemp", "pcr_cycles") and not NUMBER_RE.match(value):
                errors.append(f"assays[{i}].{key}: number only (or a range like 50-55)")
            if key == "target_subfragment" and re.search(r"\d{2,4}[FR]\b|primer", value):
                errors.append(f"assays[{i}].target_subfragment: looks like a primer name")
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
