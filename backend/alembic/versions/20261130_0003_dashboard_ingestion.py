"""Add dashboard website-ingestion lifecycle fields.

Revision ID: 20261130_0003
Revises: 20261130_0002
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261130_0003"
down_revision: str | None = "20261130_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # IF NOT EXISTS keeps fresh installs safe while the baseline migration still
    # creates tables from current metadata.
    op.execute("ALTER TABLE website_sources ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ")
    op.execute(
        "ALTER TABLE website_source_pages "
        "ADD COLUMN IF NOT EXISTS change_kind VARCHAR(24) NOT NULL DEFAULT 'new'"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_active_website_source_url "
        "ON website_sources (knowledge_base_id, base_url) "
        "WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_active_website_source_url")
    op.execute("ALTER TABLE website_source_pages DROP COLUMN IF EXISTS change_kind")
    op.execute("ALTER TABLE website_sources DROP COLUMN IF EXISTS deleted_at")
