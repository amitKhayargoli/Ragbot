"""Remove organization tenancy for single-instance operation.

Revision ID: 20261130_0005
Revises: 20261130_0004
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect, text

from alembic import op

revision: str = "20261130_0005"
down_revision: str | None = "20261130_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPED_TABLES = (
    "knowledge_bases",
    "chatbots",
    "chatbot_versions",
    "chatbot_knowledge_bases",
    "deployments",
    "deployment_knowledge_bases",
    "usage_limits",
    "website_sources",
    "website_crawl_runs",
    "website_source_pages",
    "documents",
    "document_versions",
    "document_chunks",
    "chunk_embeddings",
    "outbox",
    "processing_jobs",
)


def _drop_constraints_with_organization_id() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    constraints: list[tuple[str, str, str]] = []
    for table_name in SCOPED_TABLES:
        if not inspector.has_table(table_name):
            continue
        for constraint in inspector.get_foreign_keys(table_name):
            if "organization_id" in constraint.get("constrained_columns", []):
                constraints.append((table_name, str(constraint["name"]), "foreignkey"))
        for constraint in inspector.get_unique_constraints(table_name):
            if "organization_id" in constraint.get("column_names", []):
                constraints.append((table_name, str(constraint["name"]), "unique"))
        primary_key = inspector.get_pk_constraint(table_name)
        if "organization_id" in primary_key.get("constrained_columns", []):
            constraints.append((table_name, str(primary_key["name"]), "primary"))
    priority = {"foreignkey": 0, "unique": 1, "primary": 2}
    for table_name, constraint_name, constraint_type in sorted(
        constraints, key=lambda item: priority[item[2]]
    ):
        op.drop_constraint(constraint_name, table_name, type_=constraint_type)


def _create_single_instance_constraints() -> None:
    op.create_unique_constraint("uq_chatbots_name", "chatbots", ["name"])
    op.create_foreign_key(
        "fk_chatbots_published_version",
        "chatbots",
        "chatbot_versions",
        ["published_version_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_chatbot_versions_chatbot_version", "chatbot_versions", ["chatbot_id", "version"]
    )
    op.create_foreign_key(
        "fk_chatbot_versions_chatbot",
        "chatbot_versions",
        "chatbots",
        ["chatbot_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_primary_key(
        "pk_chatbot_knowledge_bases",
        "chatbot_knowledge_bases",
        ["chatbot_version_id", "knowledge_base_id"],
    )
    op.create_foreign_key(
        "fk_chatbot_knowledge_bases_version",
        "chatbot_knowledge_bases",
        "chatbot_versions",
        ["chatbot_version_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_chatbot_knowledge_bases_knowledge_base",
        "chatbot_knowledge_bases",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_deployments_chatbot",
        "deployments",
        "chatbots",
        ["chatbot_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_primary_key(
        "pk_deployment_knowledge_bases",
        "deployment_knowledge_bases",
        ["deployment_id", "knowledge_base_id"],
    )
    op.create_foreign_key(
        "fk_deployment_knowledge_bases_deployment",
        "deployment_knowledge_bases",
        "deployments",
        ["deployment_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_deployment_knowledge_bases_knowledge_base",
        "deployment_knowledge_bases",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint("uq_usage_limits_deployment", "usage_limits", ["deployment_id"])
    op.create_foreign_key(
        "fk_usage_limits_deployment",
        "usage_limits",
        "deployments",
        ["deployment_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_website_sources_knowledge_base",
        "website_sources",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_website_crawl_runs_source",
        "website_crawl_runs",
        "website_sources",
        ["website_source_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_website_source_pages_source_url",
        "website_source_pages",
        ["website_source_id", "canonical_url"],
    )
    op.create_foreign_key(
        "fk_website_source_pages_source",
        "website_source_pages",
        "website_sources",
        ["website_source_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_website_source_pages_last_run",
        "website_source_pages",
        "website_crawl_runs",
        ["last_seen_run_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_documents_source_url", "documents", ["website_source_id", "canonical_url"]
    )
    op.create_foreign_key(
        "fk_documents_knowledge_base",
        "documents",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_documents_website_source",
        "documents",
        "website_sources",
        ["website_source_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_document_versions_document_version",
        "document_versions",
        ["document_id", "version"],
    )
    op.create_foreign_key(
        "fk_document_versions_document",
        "document_versions",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_document_chunks_version_index",
        "document_chunks",
        ["document_version_id", "chunk_index"],
    )
    for name, column, target in (
        ("knowledge_base", "knowledge_base_id", "knowledge_bases"),
        ("document", "document_id", "documents"),
        ("document_version", "document_version_id", "document_versions"),
    ):
        op.create_foreign_key(
            f"fk_document_chunks_{name}",
            "document_chunks",
            target,
            [column],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_foreign_key(
        "fk_chunk_embeddings_chunk",
        "chunk_embeddings",
        "document_chunks",
        ["chunk_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_processing_jobs_crawl_run",
        "processing_jobs",
        "website_crawl_runs",
        ["crawl_run_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_processing_jobs_document_version",
        "processing_jobs",
        "document_versions",
        ["document_version_id"],
        ["id"],
        ondelete="CASCADE",
    )


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("organizations"):
        return
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "role" not in user_columns:
        op.add_column(
            "users",
            sa.Column("role", sa.String(16), server_default="admin", nullable=False),
        )
    organization_count = int(bind.execute(text("SELECT count(*) FROM organizations")).scalar_one())
    if organization_count > 1:
        raise RuntimeError(
            "Single-instance migration requires at most one organization; merge data first."
        )
    if inspector.has_table("organization_members"):
        op.execute(
            "UPDATE users SET role = organization_members.role "
            "FROM organization_members WHERE organization_members.user_id = users.id"
        )

    for table_name in SCOPED_TABLES:
        if inspector.has_table(table_name):
            op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table_name}"')
            op.execute(f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY')
    op.execute("DROP POLICY IF EXISTS relay_access ON outbox")
    op.execute("DROP INDEX IF EXISTS uq_active_website_source_url")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_active_scope")
    op.execute("DROP INDEX IF EXISTS ix_chunk_embeddings_active_scope")
    _drop_constraints_with_organization_id()

    for table_name in SCOPED_TABLES:
        columns = {column["name"] for column in inspect(bind).get_columns(table_name)}
        if "organization_id" in columns:
            op.drop_column(table_name, "organization_id")
    op.drop_table("organization_members")
    op.drop_table("organizations")

    _create_single_instance_constraints()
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
        "CREATE UNIQUE INDEX uq_active_website_source_url "
        "ON website_sources (knowledge_base_id, base_url) WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Downgrade requires restoring the pre-migration database backup because organization "
        "metadata was intentionally removed."
    )
