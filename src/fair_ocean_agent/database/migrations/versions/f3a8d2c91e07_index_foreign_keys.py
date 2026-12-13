"""index foreign keys that had no index

Revision ID: f3a8d2c91e07
Revises: b5d1c7e2f9a4
Create Date: 2026-12-12

SQLite does not index foreign keys by itself. These columns are looked up
by value (a run's parent sample, the evidence rows of a fact, ...), and on
the full database each lookup scanned the whole table: the rehome step
(scripts/rehome_samples.py) ran for hours on entities.parent_entity_id
(explore.md A2k). IF NOT EXISTS: rehome_samples.py may have created
ix_entities_parent_entity_id already.
"""
from typing import Sequence, Union

from alembic import op


revision: str = "f3a8d2c91e07"
down_revision: Union[str, Sequence[str], None] = "b5d1c7e2f9a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEXES = (
    ("entities", "parent_entity_id"),
    ("entities", "root_study_id"),
    ("standardized_value_evidence", "fact_id"),
    ("validation_results", "entity_id"),
    ("validation_results", "fact_id"),
    ("validation_results", "standardized_value_id"),
    ("sources", "parent_source_id"),
    ("tasks", "source_id"),
    ("data_assets", "source_id"),
    ("source_watermarks", "last_run_id"),
)


def upgrade() -> None:
    for table, column in INDEXES:
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})")


def downgrade() -> None:
    for table, column in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS ix_{table}_{column}")
