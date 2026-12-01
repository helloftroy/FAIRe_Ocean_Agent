"""Sequencer model named in a paper -> ENA instrument_model name
(2026-11-30, explore.md A2/A2c).

In the 2026-11-30 export `instrument` came only from repository run
records (3,560 study-field values, 0 from papers), although the paper-text
fact `sequencing_platform` (already mapped to `platform`) usually names
the model: "Illumina MiSeq", "Illumina Hiseq 2500", "Ion Torrent Personal
Genome Machine", "FLX Titanium Roche/454 Genome Sequencer", "PacBio RS II".
canonical_instruments() turns such text into ENA's own instrument_model
names, so paper values join repository values unchanged and the strict
export resolves both to OBI the same way (scripts/faire_strict/ontology.py
R20). Text naming no specific HTS model ("Illumina", "Macrogen Inc.",
"QIIME 2", "LightCycler 480", capillary Sanger machines) gives None.
"""
from __future__ import annotations

import re

_MODELS: tuple[tuple[re.Pattern[str], str | None], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), name)
    for pattern, name in (
        (r"\bMiSeq\b", "Illumina MiSeq"),
        (r"\bHiSeq\s*X\s*(?:Ten|10)\b", "HiSeq X Ten"),
        (r"\bHiSeq\s*X\b", "Illumina HiSeq X"),
        (r"\bHiSeq\s*(1000|1500|2000|2500|3000|4000)\b", "Illumina HiSeq {0}"),
        (r"\bNovaSeq\s*6000\b", "Illumina NovaSeq 6000"),
        (r"\bNovaSeq\s*X\s*Plus\b", "Illumina NovaSeq X Plus"),
        (r"\bNovaSeq\s*X\b", "Illumina NovaSeq X"),
        (r"\bNextSeq\s*(500|550|1000|2000)\b", "NextSeq {0}"),
        (r"\biSeq\s*100\b", "Illumina iSeq 100"),
        (r"\bMiniSeq\b", "Illumina MiniSeq"),
        (r"\bGenome\s+Analyzer\s*IIx\b", "Illumina Genome Analyzer IIx"),
        (r"\bGenome\s+Analyzer\s*II\b", "Illumina Genome Analyzer II"),
        (r"\bIon\s+(?:Torrent\s+)?(?:PGM|Personal\s+Genome\s+Machine)\b|\bIon\s+3[0-9]{2}\b", "Ion Torrent PGM"),
        (r"\bIon\s+(?:Torrent\s+)?S5\s*XL\b", "Ion Torrent S5 XL"),
        (r"\bIon\s+(?:Torrent\s+)?S5\b", "Ion Torrent S5"),
        (r"\bIon\s+(?:Torrent\s+)?Proton\b", "Ion Torrent Proton"),
        (r"\bGS\s*FLX\s*\+|\bGS\s*FLX\s*Plus\b", "454 GS FLX+"),
        (r"\b(?:GS\s*-?\s*)?FLX\s+Titanium\b|\bTitanium\b.*\b454\b|\b454\b.*\bTitanium\b", "454 GS FLX Titanium"),
        (r"\bGS\s*-?\s*FLX\b|\bGenome\s+Sequencer\s+FLX\b", "454 GS FLX"),
        (r"\bGS\s+Junior\b", "454 GS Junior"),
        (r"\bPacBio\s+RS\s*II\b|\bRS\s*II\b", "PacBio RS II"),
        (r"\bSequel\s*IIe\b", "Sequel IIe"),
        (r"\bSequel\s*II\b", "Sequel II"),
        (r"\bSequel\b", "Sequel"),
        (r"\bMinION\b", "MinION"),
        (r"\bGridION\b", "GridION"),
        (r"\bPromethION\b", "PromethION"),
        (r"\bBGISEQ[-\s]*500\b", "BGISEQ-500"),
        (r"\bDNBSEQ[-\s]*G400\b", "DNBSEQ-G400"),
        (r"\bMGISEQ[-\s]*2000\b", "MGISEQ-2000"),
    )
)


def canonical_instruments(value: str | None) -> str | None:
    """ENA instrument_model name(s) named in value, pipe-joined, or None."""
    if not value:
        return None
    found: list[str] = []
    for pattern, name in _MODELS:
        match = pattern.search(value)
        if not match:
            continue
        canonical = name.format(*match.groups()) if match.groups() else name
        # A broader pattern matching inside a more specific one already
        # found (GS FLX inside GS FLX Titanium, Sequel inside Sequel II).
        if any(canonical in existing or existing.startswith(canonical) for existing in found):
            continue
        found.append(canonical)
    return " | ".join(found) if found else None
