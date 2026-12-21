"""Create the MySQL 9 baseline schema.

Revision ID: 20261203_0001
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence

from alembic import op
from ragbot.models import Base

revision: str = "20261203_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    op.create_index(
        "ix_document_chunks_active_scope",
        "document_chunks",
        ["knowledge_base_id", "is_active"],
    )
    op.create_index(
        "ix_chunk_embeddings_active_scope",
        "chunk_embeddings",
        ["knowledge_base_id", "embedding_set_id", "is_active"],
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_embedding_sets_active ON embedding_sets "
        "((CASE WHEN status = 'active' THEN 1 ELSE NULL END))"
    )


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
