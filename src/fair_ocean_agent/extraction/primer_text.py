"""Repair PDF text damage around primer sequences (2026-11-30).

Found in a hand check of 20 papers (explore.md A2b): pypdf renders the
prime mark of 5'/3' sequence ends in some journal fonts as a glyph name or
as a zero, so no primer regex could see the sequence:

  "Euk1391f: (5 0- GTACACACCGCCCGTC-30)"            (Environ Microbiol)
  "27F (5 /H11032-AGAGTTTGATCCT GGCTCAG-3/H11032)"   (Appl Environ Microbiol)

normalize_primer_glyphs() turns those back into 5'-...-3' (using the
prime character U+2032). The zero form is only rewritten when it sits
directly against an upper-case IUPAC nucleotide run, so ordinary text such
as "50-year" or "30 min" is left alone.
"""
from __future__ import annotations

import re

PRIME = "′"
_GLYPH_PRIME_RE = re.compile(r"\s?/H11032")
_ZERO_FIVE_PRIME_RE = re.compile(
    r"(?<![\d.,])5\s?0\s?(?=[-‐–—]\s?[ACGTRYKMSWBDHVNI]{2,}[ACGTRYKMSWBDHVNI ]{4})"
)
_ZERO_THREE_PRIME_RE = re.compile(r"(?<=[ACGTRYKMSWBDHVN])(\s?[-‐–—]\s?)3\s?0(?![\d.,])")


def normalize_primer_glyphs(text: str) -> str:
    if not text:
        return text
    if "/H11032" in text:
        text = _GLYPH_PRIME_RE.sub(PRIME, text)
    if "0" in text:
        text = _ZERO_FIVE_PRIME_RE.sub("5" + PRIME, text)
        text = _ZERO_THREE_PRIME_RE.sub(lambda m: m.group(1) + "3" + PRIME, text)
    return text
