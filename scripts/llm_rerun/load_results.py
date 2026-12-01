#!/usr/bin/env python3
"""Load the LLM + regex rerun into the database (explore.md A2e,
2026-12-01). WRITES THE DATABASE unless --dry-run; run on the cluster with
cluster/run_load_rerun.sbatch (it backs the database up first).

For every study of every paper with a valid result (BUNDLE/results/*.json):

1. Retire old paper-derived facts for the fields the rerun covers: a fact
   is set to review_status = rejected when its extraction_method is one of
   the paper-text / supplement methods (TEXT_METHODS) and any of its
   mapping rules targets a COVERED field. Mapping skips rejected facts, and
   it keeps the OLDEST fact per field, so old facts must go or they would
   win over the new ones. Repository facts (BioSample, ENA ...) and paper
   facts for fields the rerun did not cover are left alone. Rejection is
   reversible (set review_status back).
2. Old regex facts (deterministic_text_search_flagging,
   primer_reference_citation) are retired for every field, and the new
   regex facts from BUNDLE/regex_facts.jsonl are added for the fields the
   LLM result does not cover (assay flags etc.).
3. The result is added as new facts, extraction_method = llm_rerun_2026_12,
   with the verbatim quote as evidence. Single-assay papers get study-level
   facts; papers with several assays get one ASSAY entity per assay (same
   as the extractor's assay_tag path), so each gets its own
   projectMetadata row.

Resumable: a study that already has llm_rerun_2026_12 facts is skipped.
Commits every --commit-every studies. Writes OUT_DIR/load_summary.csv.

Usage: python scripts/llm_rerun/load_results.py BUNDLE OUT_DIR [--dry-run] [--limit N]
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
import time
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

METHOD = "llm_rerun_2026_12"
PROMPT_VERSION = "agents_md_2026-12-01"
# result key -> fact_type_candidate that mapping/rules.py maps to that FAIRe field
FACT_TYPE = {
    "target_gene": "target_gene", "target_subfragment": "target_subfragment",
    "pcr_primer_forward": "forward_primer_sequence", "pcr_primer_reverse": "reverse_primer_sequence",
    "pcr_primer_name_forward": "forward_primer_name", "pcr_primer_name_reverse": "reverse_primer_name",
    "pcr_primer_reference_forward": "pcr_primer_reference_forward",
    "pcr_primer_reference_reverse": "pcr_primer_reference_reverse",
    "ampliconSize": "amplicon_size", "annealingTemp": "annealing_temperature", "pcr_cycles": "pcr_cycle_count",
    "neg_cont_0_1": "neg_cont_0_1", "neg_cont_type": "negative_control_type", "pos_cont_0_1": "pos_cont_0_1",
    "samp_collect_device": "samp_collect_device", "size_frac": "size_frac", "filter_material": "filter_material",
    "samp_vol_we_dna_ext": "samp_vol_we_dna_ext", "samp_store_temp": "samp_store_temp",
    "samp_store_sol": "samp_store_sol", "samp_store_dur": "samp_store_dur",
    "nucl_acid_ext_kit": "nucl_acid_ext_kit", "nucl_acid_ext_lysis": "nucl_acid_ext_lysis",
    "platform": "sequencing_platform_general", "instrument": "sequencing_instrument", "seq_kit": "seq_kit",
    "otu_seq_comp_appr": "otu_seq_comp_appr", "otu_db": "otu_db",
}
ASSAY_KEYS = ("target_gene", "target_subfragment", "pcr_primer_name_forward", "pcr_primer_name_reverse",
              "pcr_primer_forward", "pcr_primer_reverse", "ampliconSize", "annealingTemp", "pcr_cycles")
# assay-level fields with no ASSAY mapping rule stay study-level
STUDY_ONLY_ASSAY_KEYS = ("pcr_primer_reference_forward", "pcr_primer_reference_reverse")
ASSAY_TYPE = {"amplicon": "metabarcoding", "qpcr_ddpcr": "targeted",
              "shotgun_metagenome": "other: shotgun metagenomics",
              "metatranscriptome": "other: metatranscriptomics", "isolate_or_culture": "other: isolate or culture"}
COVERED = set(FACT_TYPE) | {"assay_type"}
TEXT_METHODS = {
    "llm_text_extraction", "llm_judged_quote_search", "deterministic_text_search_flagging",
    "primer_reference_citation", "section_category_term_extraction", "controlled_sample_prep_refinement",
    "downstream_analysis_technique_detection", "supplement_llm_extraction", "supplement_llm_judged_quote_search",
    "supplement_deterministic_text_search_flagging", "supplement_section_category_term_extraction",
    "mapping.primer_library",
}
REGEX_METHODS = {"deterministic_text_search_flagging", "primer_reference_citation"}


@lru_cache(maxsize=None)
def targets(fact_type: str | None, level: str | None) -> frozenset[str]:
    from fair_ocean_agent.mapping.rules import rules_for
    if not fact_type or not level:
        return frozenset()
    return frozenset(r.target_field for r in rules_for(fact_type, level))


def quote_text(item: dict) -> str:
    q = item["quote"]
    return " [...] ".join(q) if isinstance(q, list) else q


def candidates(result: dict, model: str) -> list[dict]:
    """Pure: the new facts for one result, as plain dicts."""
    out = []
    meta = {"model": model, "paper_id": result["paper_id"], "rerun": METHOD}

    def add(key, item, level="study", assay=None, fact_type=None):
        if not item:
            return
        out.append({"fact_type": fact_type or FACT_TYPE[key], "raw_field_name": key, "raw_value": item["value"],
                    "quote": quote_text(item), "level": level, "assay": assay, "meta": meta})

    kind = result["study_kind"]
    out.append({"fact_type": "study_kind", "raw_field_name": "study_kind", "raw_value": kind["value"],
                "quote": quote_text(kind), "level": "study", "assay": None, "meta": meta})
    assays = result["assays"]
    multi = len(assays) > 1
    for i, a in enumerate(assays):
        label = " ".join(v for v in (
            (a.get("target_gene") or {}).get("value"), (a.get("target_subfragment") or {}).get("value"),
            "/".join(x for x in ((a.get("pcr_primer_name_forward") or {}).get("value"),
                                 (a.get("pcr_primer_name_reverse") or {}).get("value")) if x)) if v) or f"assay {i + 1}"
        assay = {"external_id": f"{METHOD}:{result['paper_id']}:{i + 1}", "label": label} if multi else None
        level = "assay" if multi else "study"
        for key in ASSAY_KEYS:
            add(key, a.get(key), level, assay)
        for key in STUDY_ONLY_ASSAY_KEYS:
            add(key, a.get(key))
        if kind["value"] in ASSAY_TYPE:
            out.append({"fact_type": "assay_type", "raw_field_name": "assay_type",
                        "raw_value": ASSAY_TYPE["amplicon"], "quote": quote_text(kind), "level": level,
                        "assay": assay, "meta": meta})
    if not assays and kind["value"] in ASSAY_TYPE:
        out.append({"fact_type": "assay_type", "raw_field_name": "assay_type", "raw_value": ASSAY_TYPE[kind["value"]],
                    "quote": quote_text(kind), "level": "study", "assay": None, "meta": meta})
    for key, item in result["fields"].items():
        add(key, item)
    return out


def load_study(session, sid: str, pid: str, result: dict, regex_rows: list[dict], model: str) -> dict:
    """Retire the old facts and add the new ones for one study (no commit)."""
    from sqlalchemy import select
    from fair_ocean_agent.database.enums import EntityLevel, ReviewStatus, SupportType
    from fair_ocean_agent.database.models import RawFact
    from fair_ocean_agent.sources.base import RawFactCandidate
    from fair_ocean_agent.workflow.handlers import _persist_candidate_facts

    level_of = {"study": EntityLevel.STUDY, "assay": EntityLevel.ASSAY}
    old = session.scalars(select(RawFact).where(
        RawFact.study_id == sid, RawFact.extraction_method.in_(TEXT_METHODS),
        RawFact.review_status != ReviewStatus.REJECTED.value)).all()
    sources = collections.Counter(f.source_id for f in old if f.source_id
                                  and f.extraction_method in ("llm_text_extraction", "llm_judged_quote_search"))
    source_id = sources.most_common(1)[0][0] if sources else next((f.source_id for f in old if f.source_id), None)
    retired_llm = retired_regex = 0
    for f in old:
        if f.extraction_method in REGEX_METHODS:
            f.review_status = ReviewStatus.REJECTED.value
            retired_regex += 1
        elif targets(f.fact_type_candidate, f.entity_level) & COVERED:
            f.review_status = ReviewStatus.REJECTED.value
            retired_llm += 1
    new_llm = [RawFactCandidate(
        entity_level=level_of[c["level"]], fact_type_candidate=c["fact_type"],
        raw_field_name=c["raw_field_name"], raw_value=c["raw_value"],
        source_locator=f"{METHOD}:{pid}", support_type=SupportType.EXPLICIT,
        entity_external_id=c["assay"]["external_id"] if c["assay"] else None,
        entity_label=c["assay"]["label"] if c["assay"] else None,
        evidence_quote=c["quote"], confidence_metadata=c["meta"]) for c in candidates(result, model)]
    _persist_candidate_facts(session, sid, source_id, new_llm, extraction_method=METHOD, model_name=model,
                             prompt_version=PROMPT_VERSION, review_status=ReviewStatus.ACCEPTED.value)
    new_regex = [r for r in regex_rows if not (targets(r["fact_type_candidate"], r["entity_level"]) & COVERED)]
    for r in new_regex:
        session.add(RawFact(
            study_id=sid, entity_id=None, source_id=source_id, source_locator=r["source_locator"],
            raw_field_name=r["fact_type_candidate"], raw_value=r["raw_value"],
            evidence_quote=r["evidence_quote"], fact_type_candidate=r["fact_type_candidate"],
            entity_level=r["entity_level"], support_type=r["support_type"],
            extraction_method=r["extraction_method"],
            confidence_metadata={**(r.get("confidence_metadata") or {}), "rerun": METHOD},
            prompt_version=PROMPT_VERSION))
    session.flush()
    return {"retired_llm": retired_llm, "retired_regex": retired_regex, "added_llm": len(new_llm),
            "added_regex": len(new_regex)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("out")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--commit-every", type=int, default=100)
    args = ap.parse_args()
    bundle, out = Path(args.bundle), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from sqlalchemy import select
    from fair_ocean_agent.database.models import RawFact, Study
    from fair_ocean_agent.database.session import get_session_factory

    ledger = json.loads((bundle / "claude_ledger.json").read_text()) if (bundle / "claude_ledger.json").exists() else {"batches": []}
    claude_papers = {p for b in ledger["batches"] if b["out"] == "results" for p in b["papers"]}
    regex = collections.defaultdict(list)
    with open(bundle / "regex_facts.jsonl") as fh:
        for line in fh:
            r = json.loads(line)
            regex[r["study_id"]].append(r)
    work = []
    for row in csv.DictReader(open(bundle / "manifest.csv")):
        res = bundle / "results" / f"{row['paper_id']}.json"
        if res.exists():
            for sid in row["study_ids"].split("|"):
                work.append((sid, row["paper_id"], res))
    if args.limit:
        work = work[:args.limit]
    print(f"{len(work)} studies from {len({w[1] for w in work})} papers; dry run: {args.dry_run}", flush=True)

    session = get_session_factory()()
    summary = open(out / "load_summary.csv", "w", newline="")
    sw = csv.writer(summary)
    sw.writerow(["study_id", "paper_id", "model", "status", "retired_llm", "retired_regex", "added_llm",
                 "added_regex", "assays"])
    totals = collections.Counter()
    t0 = time.time()
    try:
        for n, (sid, pid, res) in enumerate(work, 1):
            if session.get(Study, sid) is None:
                sw.writerow([sid, pid, "", "study not in database", 0, 0, 0, 0, 0])
                totals["missing_study"] += 1
                continue
            if session.scalar(select(RawFact.fact_id).where(RawFact.study_id == sid,
                                                            RawFact.extraction_method == METHOD).limit(1)):
                sw.writerow([sid, pid, "", "already loaded", 0, 0, 0, 0, 0])
                totals["already_loaded"] += 1
                continue
            result = json.loads(res.read_text())
            model = "claude-sonnet-5-5" if pid in claude_papers else "codex gpt-5.6-sol"
            counts = load_study(session, sid, pid, result, regex.get(sid, []), model)
            retired_llm, retired_regex = counts["retired_llm"], counts["retired_regex"]
            new_llm, new_regex = range(counts["added_llm"]), range(counts["added_regex"])
            n_assays = len(result["assays"])
            sw.writerow([sid, pid, model, "loaded", retired_llm, retired_regex, len(new_llm), len(new_regex), n_assays])
            totals.update(loaded=1, retired_llm=retired_llm, retired_regex=retired_regex, added_llm=len(new_llm),
                          added_regex=len(new_regex))
            if n % args.commit_every == 0:
                if args.dry_run:
                    session.rollback()
                else:
                    session.commit()
                summary.flush()
                print(f"{n}/{len(work)} studies, {time.time() - t0:.0f} s, {dict(totals)}", flush=True)
        if args.dry_run:
            session.rollback()
        else:
            session.commit()
    finally:
        session.close()
        summary.close()
    print(f"done in {time.time() - t0:.0f} s: {dict(totals)}", flush=True)


if __name__ == "__main__":
    main()
