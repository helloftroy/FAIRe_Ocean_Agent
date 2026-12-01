"""Text extraction and section selection for local main-paper PDFs.

The online path prefers JATS XML because it carries real structure. Local
PDFs do not, so this module reconstructs just enough structure for the
existing extraction pipeline: clean page text, remove repeated page
furniture, split likely section headings, and return relevant sections in
the same ``{"title": ..., "text": ...}`` shape as
extraction.sections.select_relevant_sections().
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from fair_ocean_agent.extraction.primer_text import normalize_primer_glyphs
from fair_ocean_agent.extraction.sections import (
    MIN_FRAGMENT_CHARS,
    RELEVANT_SECTION_TITLE_PATTERNS,
    RESULT_DISCUSSION_SECTION_TITLE_PATTERNS,
)

_PAGE_BREAK = "\n\n\f\n\n"
_LIGATURES = str.maketrans(
    {
        "ﬁ": "fi",
        "ﬂ": "fl",
        "ﬀ": "ff",
        "ﬃ": "ffi",
        "ﬄ": "ffl",
        "\u00a0": " ",
    }
)
_HYPHENATED_LINEBREAK_RE = re.compile(r"(?<=[A-Za-z])-\n(?=[a-z])")
_PDF_HEADER_FOOTER_RE = re.compile(
    r"^(?:"
    r"\d+\s*$|"
    r".*\bdoi\b.*|"
    r"https?://.*|"
    r".*\bfrontiersin\.org\b.*|"
    r".*\bPLOS\s+ONE\b.*|"
    r".*\bCommunications\s+Biology\b.*|"
    r".*\bPeerJ\b.*DOI.*|"
    r".*\|\s*\d+\s*$"
    r")",
    re.IGNORECASE,
)
_RESULTS_OR_END_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:results?|discussion|conclusions?|references|bibliography)\b",
    re.IGNORECASE,
)
_METHODS_ROOT_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:materials?\s+and\s+methods?|methods?|methodology|experimental\s+procedures?)\b",
    re.IGNORECASE,
)
# Once a Results/Discussion/Conclusions/References heading has been seen,
# only these narrow, canonical trailing-section titles stay eligible --
# confirmed live (10.3389/fmicb.2024.1295149): a Results subsection titled
# "Taxonomic abundance of the prokaryotic..." was wrongly re-included
# because its title happens to share a keyword ("taxonomic") with
# RELEVANT_SECTION_TITLE_PATTERNS' broad Methods-subheading vocabulary,
# pulling ~14,000 chars of Results/Discussion prose into what should be a
# Methods-only extraction. The JATS XML path (extraction/sections.py)
# doesn't have this problem because real <sec> nesting lets it exclude a
# leaf by its actual parent section, not by keyword coincidence; the flat
# PDF path has no such structure to fall back on, so once we're
# definitely past the relevant zone, only this short allowlist (not the
# full keyword list) can pull a later heading back in -- Data Availability
# and Supplementary Materials legitimately sit after Discussion as their
# own top-level sections, not as its subsections.
_TRAILING_METADATA_TITLE_RE = re.compile(r"data availab|supplementary material", re.IGNORECASE)
_KNOWN_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:"
    r"abstract|introduction|materials?\s+and\s+methods?|methods?|methodology|experimental\s+procedures?|"
    r"study\s+(?:area|site)s?(?:\s+and\s+sampling\s+campaign)?|sampling(?:\s+\w+){0,5}|"
    r"sample\s+collection(?:\s+\w+){0,4}|sediment\s+sampling|water\s+sampling|"
    r"dna\s+(?:extraction|isolation|amplification|quantification)(?:\s+\w+){0,5}|"
    r"rna\s+(?:extraction|isolation|sequencing)(?:\s+\w+){0,5}|"
    r"pcr(?:\s+\w+){0,8}|qpcr(?:\s+\w+){0,6}|primer(?:\s+\w+){0,6}|"
    r"library(?:\s+\w+){0,8}|sequenc(?:ing|e)(?:\s+\w+){0,8}|"
    r"bioinformatic(?:s)?(?:\s+\w+){0,8}|data\s+analys(?:is|es)(?:\s+\w+){0,8}|"
    r"taxonom(?:y|ic)(?:\s+\w+){0,8}|quality\s+control(?:\s+\w+){0,5}|"
    r"data\s+availability|funding|acknowledg(?:e)?ments?|rights(?:\s+and\s+permissions)?|"
    r"results?|discussion|conclusions?|references|bibliography"
    r")$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PdfPageText:
    page_number: int
    text: str


@dataclass(frozen=True)
class PdfSection:
    title: str
    text: str
    start_page: int | None = None
    end_page: int | None = None


def extract_pdf_pages(content: bytes | str | Path | BinaryIO) -> list[PdfPageText]:
    """Extract text page-by-page from a PDF using pypdf.

    The plain extractor is the primary source because it usually gives
    better sentence order for two-column journal PDFs than pypdf's layout
    mode. Layout mode is still tried per page and selected only when it
    appears meaningfully cleaner.
    """
    from pypdf import PdfReader

    reader = PdfReader(_as_binary_stream(content))
    raw_pages: list[str] = []
    for page in reader.pages:
        plain = page.extract_text() or ""
        try:
            layout = page.extract_text(extraction_mode="layout") or ""
        except TypeError:
            layout = ""
        raw_pages.append(_choose_better_page_text(plain, layout))

    repeated = _repeated_page_furniture(raw_pages)
    return [
        PdfPageText(page_number=index + 1, text=_clean_page_text(raw, repeated))
        for index, raw in enumerate(raw_pages)
    ]


def extract_pdf_text(content: bytes | str | Path | BinaryIO) -> str:
    pages = extract_pdf_pages(content)
    return _PAGE_BREAK.join(page.text for page in pages if page.text).strip()


# 2026-11-30 (explore.md A2b): when the heading detector misses the
# Methods heading, PCR paragraphs end up in a section that is never sent
# (10.1111/mec.15698: Introduction + Methods folded into "Abstract"; the
# sent section was mostly Results; 10.1111/j.1755-0998.2011.03081.x: no
# section sent at all). Sentences about primers/PCR/controls in unsent,
# non-Results sections are recovered and sent first.
_RECOVER_SENTENCE_RE = re.compile(
    r"\bprimers?\b|\bPCRs?\b|\bamplif|negative\s+controls?|\bblanks?\b|no[-\s]template|"
    r"DNA\s+(?:was|were)\s+extracted|extraction\s+kit|\bsequenced\s+(?:on|using|with)\b|library\s+prep",
    re.IGNORECASE,
)
_NOT_RECOVERED_TITLE_RE = re.compile(
    r"acknowledg|references|bibliography|literature\s+cited|results?|discussion|conclusions?|"
    r"author\s+contributions|conflict|funding",
    re.IGNORECASE,
)
_PDF_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")
MAX_RECOVERED_CHARS = 12000


def _recovered_method_sentences(sections: list["PdfSection"], selected_titles: set[str]) -> str:
    chunks: list[str] = []
    for section in sections:
        if section.title in selected_titles or _NOT_RECOVERED_TITLE_RE.search(section.title) or not section.text:
            continue
        sentences = [s for s in _PDF_SENTENCE_SPLIT_RE.split(" ".join(section.text.split())) if s]
        keep = sorted({j for i, s in enumerate(sentences) if _RECOVER_SENTENCE_RE.search(s)
                       for j in (i - 1, i, i + 1) if 0 <= j < len(sentences)})
        if keep:
            chunks.append(" ".join(sentences[j] for j in keep))
    return "\n\n".join(chunks)[:MAX_RECOVERED_CHARS]


def extract_pdf_sections(content: bytes | str | Path | BinaryIO, max_chars: int = 40000) -> list[dict]:
    """Return relevant PDF sections in the same shape as JATS extraction.

    Includes subsections under a Methods-like heading until a Results,
    Discussion, Conclusions, or References heading is reached. When no
    Methods heading was found, primer/PCR/control sentences from unsent
    sections are recovered and sent first (see _recovered_method_sentences).
    """
    sections = split_pdf_sections(extract_pdf_pages(content))
    if not any(_METHODS_ROOT_RE.search(section.title) for section in sections):
        selected_once = _select_pdf_sections(sections, max_chars)
        recovered = _recovered_method_sentences(sections, {item["title"] for item in selected_once})
        if recovered:
            first = {"title": "Methods (recovered sentences)", "text": recovered,
                     "page_start": None, "page_end": None}
            rest = _select_pdf_sections(sections, max_chars - len(recovered))
            return [first, *rest]
        return selected_once
    return _select_pdf_sections(sections, max_chars)


def _select_pdf_sections(sections: list["PdfSection"], max_chars: int) -> list[dict]:
    selected: list[dict] = []
    total_chars = 0
    under_methods = False
    past_relevant_zone = False
    for section in sections:
        if total_chars >= max_chars:
            break
        title = section.title
        if _is_result_or_discussion_title(title) or _RESULTS_OR_END_RE.search(title):
            under_methods = False
            past_relevant_zone = True
            continue
        if _METHODS_ROOT_RE.search(title):
            under_methods = True
            past_relevant_zone = False
        if past_relevant_zone:
            relevant = bool(_TRAILING_METADATA_TITLE_RE.search(title))
        else:
            relevant = under_methods or _is_relevant_title(title)
        if not relevant or not section.text:
            continue
        remaining = max_chars - total_chars
        if remaining < MIN_FRAGMENT_CHARS:
            continue
        text = section.text[:remaining]
        selected.append({"title": title, "text": text, "page_start": section.start_page, "page_end": section.end_page})
        total_chars += len(text)
    return selected


def split_pdf_sections(pages: list[PdfPageText]) -> list[PdfSection]:
    sections: list[PdfSection] = []
    current_title = "Front Matter"
    current_lines: list[str] = []
    start_page: int | None = pages[0].page_number if pages else None
    end_page: int | None = start_page
    under_methods = False

    def flush() -> None:
        nonlocal current_lines
        text = _paragraph_text(current_lines)
        if text or _METHODS_ROOT_RE.search(current_title) or _RESULTS_OR_END_RE.search(current_title):
            sections.append(PdfSection(current_title, text, start_page, end_page))
        current_lines = []

    for page in pages:
        for raw_line in page.text.splitlines():
            line = _clean_line(raw_line)
            if not line:
                continue
            if _is_heading_line(line, under_methods=under_methods):
                flush()
                current_title = _normalize_heading(line)
                start_page = page.page_number
                end_page = page.page_number
                if _RESULTS_OR_END_RE.search(current_title):
                    under_methods = False
                elif _METHODS_ROOT_RE.search(current_title):
                    under_methods = True
                continue
            current_lines.append(line)
            end_page = page.page_number
    flush()
    return sections


def _as_binary_stream(content: bytes | str | Path | BinaryIO) -> BinaryIO:
    if isinstance(content, bytes):
        return io.BytesIO(content)
    if isinstance(content, (str, Path)):
        return Path(content).open("rb")
    return content


def _choose_better_page_text(plain: str, layout: str) -> str:
    if not layout.strip():
        return plain
    plain_score = _text_quality_score(plain)
    layout_score = _text_quality_score(layout)
    return layout if layout_score > plain_score + 0.15 else plain


def _text_quality_score(text: str) -> float:
    cleaned = _normalize_unicode(text)
    if not cleaned.strip():
        return 0.0
    words = re.findall(r"[A-Za-z][A-Za-z-]{2,}", cleaned)
    spaces = cleaned.count(" ")
    lines = [line for line in cleaned.splitlines() if line.strip()]
    very_wide_spaces = sum(1 for line in lines if re.search(r"\S\s{8,}\S", line))
    joined_words = len(re.findall(r"[a-z]{18,}", cleaned))
    return len(words) / max(len(cleaned), 1) + spaces / max(len(cleaned), 1) * 0.1 - very_wide_spaces * 0.02 - joined_words * 0.01


def _normalize_unicode(text: str) -> str:
    # normalize_primer_glyphs: "5 0-ACGT...-30" / "5 /H11032-" font damage
    # back to 5'-...-3' (extraction/primer_text.py, 2026-11-30).
    return normalize_primer_glyphs(unicodedata.normalize("NFKC", text.translate(_LIGATURES)))


def _repeated_page_furniture(raw_pages: list[str]) -> set[str]:
    counts: Counter[str] = Counter()
    for raw in raw_pages:
        seen_on_page: set[str] = set()
        for line in raw.splitlines():
            cleaned = _clean_line(line).casefold()
            if cleaned:
                seen_on_page.add(cleaned)
        counts.update(seen_on_page)
    threshold = max(3, len(raw_pages) // 3)
    return {line for line, count in counts.items() if count >= threshold and len(line) <= 120}


def _clean_page_text(raw: str, repeated_lines: set[str]) -> str:
    text = _normalize_unicode(raw)
    text = _HYPHENATED_LINEBREAK_RE.sub("", text)
    lines = []
    for line in text.splitlines():
        cleaned = _clean_line(line)
        if not cleaned:
            continue
        if cleaned.casefold() in repeated_lines:
            continue
        if _PDF_HEADER_FOOTER_RE.match(cleaned):
            continue
        lines.append(cleaned)
    return "\n".join(lines)


def _clean_line(line: str) -> str:
    line = _normalize_unicode(line)
    line = re.sub(r"\s+", " ", line).strip()
    line = re.sub(r"(?<=\w)\s+([,.;:])", r"\1", line)
    line = re.sub(r"([([])\s+", r"\1", line)
    line = re.sub(r"\s+([])])", r"\1", line)
    return line


def _is_heading_line(line: str, *, under_methods: bool = False) -> bool:
    clean = _normalize_heading(line)
    if not clean or len(clean) > 140:
        return False
    if clean.endswith((".", ",", ";", ":")) and not clean.isupper():
        return False
    if _KNOWN_HEADING_RE.match(clean):
        return True
    if under_methods and _is_generic_methods_subheading(clean):
        return True
    return False


_HEADING_LIST_CONJUNCTION_RE = re.compile(r"^[A-Za-z][\w\s]*(?:,\s*[A-Za-z][\w\s]*)+,?\s+and\s+[A-Za-z][\w\s]*$")


def _is_generic_methods_subheading(line: str) -> bool:
    words = line.split()
    if not (2 <= len(words) <= 10):
        return False
    if any(char in line for char in ".;:()=#"):
        return False
    if "," in line:
        # Real gap found live (10.3390/microorganisms10030558): "2.2. DNA
        # Extraction, Amplification, and Sequence Analysis" was never
        # recognized as a heading -- a bare comma anywhere unconditionally
        # rejected it, even though "X, Y, and Z" is an entirely normal way
        # to title a methods subsection covering several steps. Left the
        # whole Methods section (site description through bioinformatics,
        # 40+ sentences) merged into one undifferentiated paragraph instead
        # of splitting at this real subsection boundary. Only this narrow
        # list-conjunction shape is allowed through; any other comma usage
        # (a genuine running-text sentence) still gets rejected below.
        if not _HEADING_LIST_CONJUNCTION_RE.match(line):
            return False
    if re.search(r"\d|[<>≤≥~±×]|[α-ωΑ-Ωµ]", line):
        return False
    if not line[:1].isupper():
        return False
    letters = re.findall(r"[A-Za-z]", line)
    if not letters:
        return False
    titleish_words = sum(1 for word in words if word[:1].isupper() or word.isupper())
    return titleish_words >= max(1, len(words) // 2)


def _normalize_heading(line: str) -> str:
    line = _clean_line(line).strip()
    line = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", line)
    return line.strip()


def _paragraph_text(lines: list[str]) -> str:
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        if _is_heading_line(line, under_methods=True):
            if current:
                paragraphs.append(" ".join(current))
                current = []
            paragraphs.append(line)
            continue
        current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    text = "\n\n".join(paragraphs)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def _is_relevant_title(title: str) -> bool:
    return bool(title and any(pattern.search(title) for pattern in RELEVANT_SECTION_TITLE_PATTERNS))


def _is_result_or_discussion_title(title: str) -> bool:
    return bool(title and any(pattern.search(title) for pattern in RESULT_DISCUSSION_SECTION_TITLE_PATTERNS))
