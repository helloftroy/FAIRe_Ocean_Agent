"""FAIR_OCEAN_SQLITE_IMMUTABLE opens the database read-only without
locking (2026-11-30, parallel export shards on Lustre)."""
import sqlite3

import pytest
from sqlalchemy import text

from fair_ocean_agent.database import session as session_module


def test_immutable_engine_reads_but_cannot_write(tmp_path, monkeypatch):
    db = tmp_path / "x.db"
    c = sqlite3.connect(db)
    c.execute("create table t (v)")
    c.execute("insert into t values (1)")
    c.commit()
    c.close()
    monkeypatch.setenv("FAIR_OCEAN_DATABASE_URL", f"sqlite:///{db}")
    monkeypatch.setenv("FAIR_OCEAN_SQLITE_IMMUTABLE", "1")
    session_module.reset_engine_cache()
    try:
        engine = session_module.get_engine()
        with engine.connect() as conn:
            assert conn.execute(text("select v from t")).scalar() == 1
            with pytest.raises(Exception, match="readonly"):
                conn.execute(text("insert into t values (2)"))
    finally:
        session_module.reset_engine_cache()
