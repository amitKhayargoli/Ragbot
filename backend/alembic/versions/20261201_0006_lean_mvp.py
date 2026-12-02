"""Contract the historical platform schema to the lean MVP.

Revision ID: 20261201_0006
Revises: 20261130_0005
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261201_0006"
down_revision: str | None = "20261130_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table_name: str) -> set[str]:
    return {column["name"] for column in inspect(op.get_bind()).get_columns(table_name)}


def _drop_foreign_keys_for(column_name: str) -> None:
    for foreign_key in inspect(op.get_bind()).get_foreign_keys("chatbots"):
        if column_name in foreign_key.get("constrained_columns", []):
            op.drop_constraint(str(foreign_key["name"]), "chatbots", type_="foreignkey")


def upgrade() -> None:
    inspector = inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "chatbots" in tables:
        chatbot_columns = _columns("chatbots")
        if "configuration" not in chatbot_columns:
            op.add_column(
                "chatbots",
                sa.Column(
                    "configuration",
                    postgresql.JSONB(),
                    server_default=sa.text("'{}'::jsonb"),
                    nullable=False,
                ),
            )
            if "draft_configuration" in chatbot_columns:
                op.execute("UPDATE chatbots SET configuration = draft_configuration")
            if "chatbot_versions" in tables and "published_version_id" in chatbot_columns:
                op.execute(
                    "UPDATE chatbots AS c SET configuration = cv.configuration "
                    "FROM chatbot_versions AS cv WHERE cv.id = c.published_version_id"
                )
        if "knowledge_base_id" not in chatbot_columns:
            op.add_column(
                "chatbots",
                sa.Column("knowledge_base_id", postgresql.UUID(as_uuid=True), nullable=True),
            )
            if "chatbot_knowledge_bases" in tables and "published_version_id" in chatbot_columns:
                op.execute(
                    "UPDATE chatbots AS c SET knowledge_base_id = ("
                    "SELECT ckb.knowledge_base_id FROM chatbot_knowledge_bases AS ckb "
                    "WHERE ckb.chatbot_version_id = c.published_version_id "
                    "ORDER BY ckb.knowledge_base_id::text LIMIT 1)"
                )
            if "draft_knowledge_base_ids" in chatbot_columns:
                op.execute(
                    "UPDATE chatbots AS c SET knowledge_base_id = COALESCE(knowledge_base_id, ("
                    "SELECT value::uuid FROM jsonb_array_elements_text(c.draft_knowledge_base_ids) "
                    "AS value ORDER BY value LIMIT 1))"
                )
            op.create_foreign_key(
                "fk_chatbots_knowledge_base",
                "chatbots",
                "knowledge_bases",
                ["knowledge_base_id"],
                ["id"],
                ondelete="RESTRICT",
            )
        for old_column in (
            "published_version_id",
            "draft_configuration",
            "draft_knowledge_base_ids",
        ):
            if old_column in chatbot_columns:
                if old_column == "published_version_id":
                    _drop_foreign_keys_for(old_column)
                op.drop_column("chatbots", old_column)

    for table_name in (
        "usage_limits",
        "deployment_knowledge_bases",
        "chatbot_knowledge_bases",
        "chatbot_versions",
        "processing_jobs",
        "outbox",
    ):
        if table_name in tables:
            op.drop_table(table_name)

    if "documents" in tables and "context_tags" in _columns("documents"):
        op.drop_column("documents", "context_tags")
    if "document_chunks" in tables:
        chunk_columns = _columns("document_chunks")
        op.execute("DROP INDEX IF EXISTS ix_document_chunks_search")
        if "context_tags" in chunk_columns:
            op.drop_column("document_chunks", "context_tags")
        if "search_vector" in chunk_columns:
            op.drop_column("document_chunks", "search_vector")

    if "users" in tables and "role" in _columns("users"):
        op.drop_column("users", "role")

    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ragbot_worker') "
        "THEN DROP OWNED BY ragbot_worker; END IF; END $$"
    )
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ragbot_relay') "
        "THEN DROP OWNED BY ragbot_relay; END IF; END $$"
    )
    op.execute("DROP ROLE IF EXISTS ragbot_worker")
    op.execute("DROP ROLE IF EXISTS ragbot_relay")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ragbot_app")


def downgrade() -> None:
    raise RuntimeError(
        "This contraction removes historical version, limit, queue, and role data. "
        "Restore the pre-migration database backup to roll back."
    )
