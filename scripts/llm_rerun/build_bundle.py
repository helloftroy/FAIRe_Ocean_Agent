#!/usr/bin/env python3
"""Build the paper bundle for the LLM + regex rerun (2026-11-30, explore.md
A2e). Read-only on the database; no network (Europe PMC full text only from
the HTTP cache, local PDFs from the usual PDF directory).

For every study in STUDY_LIST (study_id, priority, reason), finds the text
the pipeline would read -- local PDF first, else cached Europe PMC XML --
and selects sections with the current (fixed) extractors. Studies sharing
a paper (same DOI, else PMCID) share one paper file.

Writes OUT_DIR/:
  papers/<paper_id>.md   header, regex hints, abstract, method text
  manifest.csv           paper_id, study_ids, doi, pmcid, text_source,
                         priority, text_chars
  regex_facts.jsonl      the new deterministic facts per study
                         (controlled search + primer references), for the
                         loader to replace the old ones
  skipped.csv            study_id, reason (no DOI/PMCID, no cached text ...)

Usage (cluster):
  FAIR_OCEAN_SQLITE_IMMUTABLE=1 python scripts/llm_rerun/build_bundle.py STUDY_LIST OUT_DIR
Local test without the database (study_id,doi list; PDFs under data/*/):
  python scripts/llm_rerun/build_bundle.py --no-db STUDY_DOI_CSV OUT_DIR
"""
from __future__ import annotations

import csv
import glob
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from fair_ocean_agent.extraction.pdf import extract_pdf_sections, extract_pdf_text  # noqa: E402
from fair_ocean_agent.extraction.publication_metadata import (  # noqa: E402
    extract_primer_reference_citations,
    extract_primer_reference_citations_from_text,
)
from fair_ocean_agent.extraction.search_flags import (  # noqa: E402
    detect_controlled_search_facts,
    detect_text_search_flags,
)
from fair_ocean_agent.extraction.section_categories import derive_pcr_0_1_from_category_detection  # noqa: E402
from fair_ocean_agent.extraction.sections import select_relevant_sections  # noqa: E402
from fair_ocean_agent.extraction.study_factor import _abstract_from_article_text  # noqa: E402

MAX_TEXT_CHARS = 60000
HINT_FIELDS = (
    "assay_type", "target_gene", "forward_primer_name", "reverse_primer_name",
    "forward_primer_sequence", "reverse_primer_sequence", "seq_kit",
)
PRIMER_NAME_FIELDS = {"pcr_primer_name_forward": "forward_primer_name", "pcr_primer_name_reverse": "reverse_primer_name"}


def paper_id_for(doi: str | None, pmcid: str | None) -> str:
    key = (doi or pmcid or "").lower()
    return re.sub(r"[^a-z0-9]+", "_", key).strip("_")[:120]


def regex_facts(sections: list[dict], full_text: str | None, xml: str | None) -> list:
    texts = tuple((s["title"], s["text"]) for s in sections)
    flags = list(detect_text_search_flags(texts, locator_prefix="rerun"))
    pcr = derive_pcr_0_1_from_category_detection(list(texts))
    if pcr is not None:
        flags.append(pcr)
    active = frozenset(f.fact_type_candidate for f in flags)
    facts = list(detect_controlled_search_facts(texts, locator_prefix="rerun", active_flags=active))
    names = {k: (next((f.raw_value for f in facts if f.fact_type_candidate == v), "") or "").split(" | ")[0]
             for k, v in PRIMER_NAME_FIELDS.items()}
    if xml:
        facts += extract_primer_reference_citations(xml, names, locator_prefix="rerun")
    elif full_text:
        facts += extract_primer_reference_citations_from_text(full_text, names, locator_prefix="rerun")
    return facts


def render(paper_id: str, studies: list[str], doi: str | None, pmcid: str | None, source: str,
           abstract: str | None, sections: list[dict], facts: list) -> str:
    out = [f"# Paper {paper_id}", "", f"- study_ids: {', '.join(studies)}", f"- doi: {doi or ''}",
           f"- pmcid: {pmcid or ''}", f"- text_source: {source}", "",
           "## Regex hints (deterministic search; may be wrong or incomplete -- verify against the text)", ""]
    for f in facts:
        if f.fact_type_candidate in HINT_FIELDS:
            out.append(f"- {f.fact_type_candidate}: {f.raw_value}")
    out += ["", "## Abstract", "", (abstract or "(not found)").strip(), "", "## Methods text", ""]
    used = 0
    for s in sections:
        text = s["text"].strip()
        if used + len(text) > MAX_TEXT_CHARS:
            text = text[: max(0, MAX_TEXT_CHARS - used)]
        if not text:
            break
        out += [f"### {s['title']}", "", text, ""]
        used += len(text)
    # PDF text can hold NUL glyphs (often a minus sign); they make grep treat
    # the file as binary, so mark them as unknown characters instead.
    return "\n".join(out).replace("\x00", "�")


def load_text(pdf_path: Path | None, xml: str | None):
    if pdf_path is not None:
        return "local_pdf", extract_pdf_sections(pdf_path), extract_pdf_text(pdf_path), None
    return "europe_pmc_xml", select_relevant_sections(xml), None, xml


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    no_db = "--no-db" in sys.argv
    study_csv, out = Path(args[0]), Path(args[1])
    (out / "papers").mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(study_csv.open()))

    papers: dict[str, dict] = {}
    skipped: list[tuple[str, str]] = []
    if no_db:
        pdfs = {Path(p).stem.lower(): Path(p) for p in glob.glob("data/*/*.pdf")}
        for r in rows:
            doi = r.get("doi")
            pdf = pdfs.get((doi or "").lower().replace("/", "_"))
            if pdf is None:
                skipped.append((r["study_id"], "no local pdf"))
                continue
            pid = paper_id_for(doi, None)
            papers.setdefault(pid, {"doi": doi, "pmcid": None, "pdf": pdf, "xml": None, "studies": [],
                                    "priority": r.get("priority", "")})["studies"].append(r["study_id"])
    else:
        from fair_ocean_agent.database.enums import IdentifierType
        from fair_ocean_agent.database.models import Study
        from fair_ocean_agent.database.session import session_scope
        from fair_ocean_agent.sources.europe_pmc import EuropePmcAdapter
        from fair_ocean_agent.workflow.handlers import (
            _build_enabled_adapters, _identifier_value, _local_pdf_path_for_study,
        )
        europe_pmc = _build_enabled_adapters().get("europe_pmc")
        with session_scope() as session:
            for i, r in enumerate(rows):
                sid = r["study_id"]
                study = session.get(Study, sid)
                if study is None:
                    skipped.append((sid, "study not in database"))
                    continue
                doi = _identifier_value(session, sid, IdentifierType.DOI)
                pmcid = _identifier_value(session, sid, IdentifierType.PMCID)
                pdf = _local_pdf_path_for_study(session, study)
                xml = None
                if pdf is None:
                    if not pmcid:
                        skipped.append((sid, "no local pdf and no pmcid"))
                        continue
                    if not (isinstance(europe_pmc, EuropePmcAdapter) and europe_pmc.has_cached_fulltext(pmcid)):
                        skipped.append((sid, "europe pmc full text not cached"))
                        continue
                pid = paper_id_for(doi, pmcid)
                entry = papers.setdefault(pid, {"doi": doi, "pmcid": pmcid, "pdf": pdf, "xml": None,
                                                "studies": [], "priority": r["priority"]})
                entry["studies"].append(sid)
                entry["priority"] = min(entry["priority"], r["priority"])
                if i % 200 == 0:
                    print(f"{i}/{len(rows)} studies, {len(papers)} papers", flush=True)
            for pid, p in papers.items():
                if p["pdf"] is None:
                    p["xml"] = europe_pmc.fetch_fulltext_xml(p["pmcid"])

    with open(out / "manifest.csv", "w", newline="") as mh, open(out / "regex_facts.jsonl", "w") as fh:
        mw = csv.writer(mh)
        mw.writerow(["paper_id", "study_ids", "doi", "pmcid", "text_source", "priority", "text_chars"])
        for n, (pid, p) in enumerate(sorted(papers.items(), key=lambda kv: (str(kv[1]["priority"]), kv[0]))):
            try:
                source, sections, full_text, xml = load_text(p["pdf"], p["xml"])
            except Exception as exc:  # unreadable PDF / XML
                for sid in p["studies"]:
                    skipped.append((sid, f"text extraction failed: {exc.__class__.__name__}"))
                continue
            if not sections:
                for sid in p["studies"]:
                    skipped.append((sid, "no sections"))
                continue
            abstract = _abstract_from_article_text(full_text or xml)
            facts = regex_facts(sections, full_text, xml)
            text = render(pid, p["studies"], p["doi"], p["pmcid"], source, abstract, sections, facts)
            (out / "papers" / f"{pid}.md").write_text(text)
            mw.writerow([pid, "|".join(p["studies"]), p["doi"] or "", p["pmcid"] or "", source, p["priority"],
                         len(text)])
            for sid in p["studies"]:
                for f in facts:
                    fh.write(json.dumps({
                        "study_id": sid, "paper_id": pid, "fact_type_candidate": f.fact_type_candidate,
                        "raw_value": f.raw_value, "evidence_quote": f.evidence_quote,
                        "source_locator": f.source_locator, "support_type": f.support_type.value,
                        "entity_level": f.entity_level.value,
                        "extraction_method": "primer_reference_citation"
                        if "primer_reference" in (f.source_locator or "") else "deterministic_text_search_flagging",
                        "confidence_metadata": f.confidence_metadata,
                    }, default=str) + "\n")
            if n % 100 == 0:
                print(f"wrote {n}/{len(papers)} papers", flush=True)
    with open(out / "skipped.csv", "w", newline="") as sh:
        w = csv.writer(sh)
        w.writerow(["study_id", "reason"])
        w.writerows(skipped)
    (out / "results").mkdir(exist_ok=True)
    codex_dir = Path(__file__).resolve().parent / "codex"
    for name in ("AGENTS.md", "validate_result.py", "example_result.json"):
        (out / name).write_text((codex_dir / name).read_text())
    print(f"papers: {len(papers)}; skipped studies: {len(skipped)}; wrote {out}")


if __name__ == "__main__":
    main()
