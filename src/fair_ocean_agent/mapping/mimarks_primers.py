"""Parse a BioSample / MIxS `pcr_primers` attribute into FAIRe primer fields
(2026-11-30).

Found in explore.md A2b/A2c: BioSample "pcr primers" / "pcr_primers"
attributes were never read by any mapping rule, so they only reached the
sample's source_unmapped text while pcr_primer_forward/_reverse stayed
empty. The 2026-11-30 export holds 713 distinct values, e.g.

  FWD:CCTACGGGNGGCWGCAG;REV:GACTACHVGGGTATCTAATCC   (MIxS standard)
  FWD:_{GCTTGTCTCAAAGATTAAGCC}_REV:_{CCTGCTGCCTTCCTTRGA}
  F 5'-CCTACGGGNGGCWGCAG-3' R 5'-GGACTACNVGGGTWTCTAAT-3'
  fwd_name: F04mod (5-GCTTGWCTCAAAGATTAAGCC-3) rev_name: R22mod (5-...-3)
  U341F (5-CGGCAACGAGCGCAACCC3) and U806R (5-CCATTGTAGCACGTGTGTAGCC-3)
  341F (CCTACGGGNGGCWGCAG)-805R(GACTACHVGGGTATCTAATCC)
  CYGCGGTAATTCCAGCTC (E572F) / AYGGTATCTRATCRTCTTYG (E1009R)
  27F GAGTTTGATCNTGGCTCAG ; 519R GTN TTA CNG CGG CKG CTG
  515F/806R,  27f-338r,  S-D-Arch-0349-a-S-17/S-D-Arch-0915-a-A-20

Approach: find every primer sequence (a run of >= 12 IUPAC letters, after
undoing 5'/3' marks and codon-spaced writing) and every primer-name token
(digits plus an F/R ending, FWD/REV inside the name, or SILVA probe
nomenclature), in order. Direction of each item: a label right before it
(FWD/REV/F/R/forward/reverse/fwd_name/rev_seq ...) first, then a name's
own F/R ending (a sequence takes the direction of the name written right
next to it), then order (first forward, second) when exactly two items of
that kind are unlabelled. Anything still unclear is left out: a wrong
primer is worse than a missing one.
"""
from __future__ import annotations

import re

_IUPAC = "ACGTRYSWKMBDHVNI"
_SEQ_RE = re.compile(rf"(?<![A-Za-z])[{_IUPAC}]{{12,}}(?![a-z])")
_CODON_SPACED_RE = re.compile(rf"(?<![A-Za-z])[{_IUPAC}]{{2,5}}(?: [{_IUPAC}]{{1,5}}){{2,}}(?![A-Za-z])")
_FIVE_PRIME_RE = re.compile(rf"(?<![A-Za-z0-9])5\s*['′’`_?]?\s*-?\s*(?=[{_IUPAC}]{{6}})")
_THREE_PRIME_RE = re.compile(rf"(?<![A-Za-z])([{_IUPAC}]{{8,}})\s*-?\s*3\s*['′’`]?(?![0-9])")
_BARCODE_PLACEHOLDER_RE = re.compile(r"(?<![A-Za-z])[A-Z]?x{4,}")
_LABEL_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<label>fwd_name|rev_name|fwd_seq|rev_seq|fwd|rev|forward|reverse|[FR](?=\s*[-:]|\s+5|\s*\())"
    r"(?:\s+primer)?\s*(?:\([^)]{0,20}\))?\s*[:=]?",
    re.IGNORECASE,
)
_SILVA_NAME = r"[SO]-[A-Z]-[A-Za-z]{3,5}-\d{4}-[a-z]-[SA]-\d{2}"
_NAME_RE = re.compile(
    rf"(?<![A-Za-z0-9_])(?P<name>{_SILVA_NAME}"
    r"|[A-Za-z]{2,12}(?:FWD|REV)\d+(?:_modified)?"
    r"|(?:[A-Za-z]{1,12}[_-]?)?\d{1,4}[A-Za-z]{0,8}?(?:[FfRr]|FWD\d*|REV\d*)(?:-?[A-Z]{1,2}\b|mod\b|_modified\b)?)"
    r"(?![A-Za-z0-9])"
)


def _normalize(value: str) -> str:
    text = re.sub(r"[_{}\[\]]+", " ", value)
    text = _BARCODE_PLACEHOLDER_RE.sub("", text)
    text = _FIVE_PRIME_RE.sub(" ", text)
    text = _THREE_PRIME_RE.sub(r"\1 ", text)
    text = _CODON_SPACED_RE.sub(lambda m: m.group(0).replace(" ", "") if len(m.group(0).replace(" ", "")) >= 12 else m.group(0), text)
    return " ".join(text.split())


def _label_direction(label: str) -> str:
    return "forward" if label.lower().startswith("f") else "reverse"


def _name_direction(name: str) -> str | None:
    silva = re.fullmatch(r".*-[a-z]-(?P<sense>[SA])-\d{2}", name)
    if silva:
        return "forward" if silva.group("sense") == "S" else "reverse"
    upper = name.upper()
    if "FWD" in upper:
        return "forward"
    if "REV" in upper:
        return "reverse"
    core = re.sub(r"(?:-?[A-Z]{1,2}|mod|_modified)$", "", name) if name[-1:] not in "FfRr" else name
    if core[-1:] in ("F", "f"):
        return "forward"
    if core[-1:] in ("R", "r"):
        return "reverse"
    return None


def _items(text: str) -> list[dict]:
    """Sequences and names in text order, each with an explicit label
    direction (or None) and its span."""
    labels = [(m.start(), m.end(), _label_direction(m.group("label"))) for m in _LABEL_RE.finditer(text)]
    found: list[dict] = []
    seq_spans = []
    for m in _SEQ_RE.finditer(text):
        seq_spans.append(m.span())
        found.append({"kind": "sequence", "value": m.group(0), "start": m.start(), "end": m.end()})
    for m in _NAME_RE.finditer(text):
        if any(s <= m.start() < e for s, e in seq_spans):
            continue
        name = m.group("name")
        if not any(ch.isdigit() for ch in name):
            continue
        found.append({"kind": "name", "value": name, "start": m.start(), "end": m.end()})
    found.sort(key=lambda item: item["start"])
    for item in found:
        item["label"] = None
        for start, end, direction in labels:
            gap = text[end:item["start"]]
            if 0 <= item["start"] - end <= 3 or (end <= item["start"] and re.fullmatch(r"[\s:=(]*(?:\S+\s*[:(]\s*)?", gap)):
                if not any(other["start"] < item["start"] and other["start"] >= end for other in found if other is not item):
                    item["label"] = direction
    return found


_LABELLED_NAME_RE = re.compile(r"(?<![A-Za-z])(?P<direction>fwd|rev)_name\s*:\s*(?P<name>[^\s(;,]+)", re.IGNORECASE)


def parse_pcr_primers(value: str | None) -> dict[str, str | None]:
    """{"forward_sequence", "reverse_sequence", "forward_name", "reverse_name"}."""
    out: dict[str, str | None] = {
        "forward_sequence": None, "reverse_sequence": None, "forward_name": None, "reverse_name": None,
    }
    if not value or not value.strip() or len(value) > 400:
        return out
    text = _normalize(value)
    items = _items(text)
    # A name written right before or right after a sequence describes it.
    for index, item in enumerate(items):
        item["direction"] = item["label"] or (_name_direction(item["value"]) if item["kind"] == "name" else None)
    for index, item in enumerate(items):
        if item["kind"] != "sequence" or item["direction"]:
            continue
        neighbours = [items[j] for j in (index - 1, index + 1) if 0 <= j < len(items) and items[j]["kind"] == "name"]
        near = [n for n in neighbours if abs((n["start"] if n["start"] > item["start"] else n["end"]) - (item["end"] if n["start"] > item["start"] else item["start"])) <= 4]
        directions = {n["direction"] for n in near if n["direction"]}
        if len(directions) == 1:
            item["direction"] = directions.pop()
    for kind in ("sequence", "name"):
        of_kind = [item for item in items if item["kind"] == kind]
        unlabelled = [item for item in of_kind if not item["direction"]]
        if len(of_kind) == 2 and len(unlabelled) == 2:
            unlabelled[0]["direction"], unlabelled[1]["direction"] = "forward", "reverse"
        elif len(of_kind) == 2 and len(unlabelled) == 1:
            known = next(item["direction"] for item in of_kind if item["direction"])
            unlabelled[0]["direction"] = "reverse" if known == "forward" else "forward"
    for item in items:
        if item["direction"] and out[f"{item['direction']}_{item['kind']}"] is None:
            out[f"{item['direction']}_{item['kind']}"] = item["value"]
    # "fwd_name: F04mod (...)": an explicitly labelled name is taken as is,
    # even when it has no digit / F-R ending of its own.
    for m in _LABELLED_NAME_RE.finditer(value):
        key = "forward_name" if m.group("direction").lower() == "fwd" else "reverse_name"
        out[key] = m.group("name").strip(" :")
    if out["forward_sequence"] and out["forward_sequence"] == out["reverse_sequence"]:
        out["forward_sequence"] = out["reverse_sequence"] = None
    return out


def forward_sequence(value: str) -> str | None:
    return parse_pcr_primers(value)["forward_sequence"]


def reverse_sequence(value: str) -> str | None:
    return parse_pcr_primers(value)["reverse_sequence"]


def forward_name(value: str) -> str | None:
    return parse_pcr_primers(value)["forward_name"]


def reverse_name(value: str) -> str | None:
    return parse_pcr_primers(value)["reverse_name"]
