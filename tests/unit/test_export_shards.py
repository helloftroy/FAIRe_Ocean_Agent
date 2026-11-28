"""Sharded FAIRe export (export-faire --shard I/N + scripts/merge_export_shards.py)
must give the same rows as one unsharded export (2026-11-28)."""
import csv
import runpy
import sys
from pathlib import Path

from sqlalchemy import select

from fair_ocean_agent.database.models import Study
from fair_ocean_agent.exports.faire import export_faire

from tests.unit.test_exports_faire import _minimal_mapped_study

MERGE = Path(__file__).resolve().parents[2] / "scripts" / "merge_export_shards.py"
TABLES = ("projectMetadata", "sampleMetadata", "experimentRunMetadata")


def _rows(path: Path) -> tuple[list[str], list[tuple]]:
    with path.open(newline="") as f:
        r = csv.reader(f)
        header = next(r)
        return header, sorted(tuple(row) for row in r)


def test_sharded_export_matches_full_export(db_session, tmp_path, monkeypatch):
    for i in range(5):
        _minimal_mapped_study(db_session, bioproject=f"PRJNA{i}", biosample=f"SAMN{i}", run_accession=f"SRR{i}")

    export_faire(db_session, tmp_path / "full", tables=list(TABLES))

    ids = list(db_session.scalars(select(Study.study_id).order_by(Study.study_id)))
    n = 2
    for i in range(n):
        export_faire(db_session, tmp_path / "shards" / f"shard_{i}", study_ids=ids[i::n], tables=list(TABLES))
    monkeypatch.setattr(sys, "argv", ["merge", str(tmp_path / "shards"), str(n), str(tmp_path / "merged")])
    runpy.run_path(str(MERGE), run_name="__main__")

    for table in TABLES:
        full = _rows(tmp_path / "full" / f"{table}.csv")
        merged = _rows(tmp_path / "merged" / f"{table}.csv")
        assert merged == full, table
        assert len(full[1]) == 5, table


def test_merge_refuses_when_a_shard_is_missing(db_session, tmp_path, monkeypatch):
    _minimal_mapped_study(db_session, bioproject="PRJNA9", biosample="SAMN9", run_accession="SRR9")
    export_faire(db_session, tmp_path / "shards" / "shard_0", tables=list(TABLES))
    monkeypatch.setattr(sys, "argv", ["merge", str(tmp_path / "shards"), "2", str(tmp_path / "merged")])
    try:
        runpy.run_path(str(MERGE), run_name="__main__")
    except SystemExit as e:
        assert "shard_1" in str(e)
    else:
        raise AssertionError("merge should refuse with a missing shard")
