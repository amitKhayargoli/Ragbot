"""Create knowledge and ingestion foundation.

Revision ID: 20261130_0001
Revises:
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from sqlalchemy import text

from alembic import op
from ragbot.models import Base

revision: str = "20261130_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    bind.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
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
        "CREATE UNIQUE INDEX uq_embedding_sets_active "
        "ON embedding_sets (status) WHERE status = 'active'"
    )

    op.execute(
        "INSERT INTO embedding_sets (id, provider, model, dimension, status) "
        "VALUES (gen_random_uuid(), 'jina', 'jina-embeddings-v5-omni-small', 1024, 'active')"
    )

    op.execute("GRANT USAGE ON SCHEMA public TO ragbot_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ragbot_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ragbot_app")


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
