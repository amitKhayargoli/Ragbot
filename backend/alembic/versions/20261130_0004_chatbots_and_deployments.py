"""Add chatbot versions and deployments.

Revision ID: 20261130_0004
Revises: 20261130_0003
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261130_0004"
down_revision: str | None = "20261130_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPLICATION_TABLES = (
    "chatbots",
    "deployments",
)


def upgrade() -> None:
    bind = op.get_bind()
    # The baseline migration creates current metadata on a fresh database. The
    # guard keeps this additive migration valid for both fresh and existing DBs.
    if not inspect(bind).has_table("chatbots"):
        op.create_table(
            "chatbots",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), server_default="", nullable=False),
            sa.Column("status", sa.String(24), server_default="active", nullable=False),
            sa.Column(
                "draft_configuration",
                postgresql.JSONB(),
                server_default=sa.text("'{}'::jsonb"),
                nullable=False,
            ),
            sa.Column(
                "draft_knowledge_base_ids",
                postgresql.JSONB(),
                server_default=sa.text("'[]'::jsonb"),
                nullable=False,
            ),
            sa.Column("published_version_id", postgresql.UUID(as_uuid=True)),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("organization_id", "id"),
            sa.UniqueConstraint("organization_id", "name"),
        )
        op.create_table(
            "chatbot_versions",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("chatbot_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("configuration", postgresql.JSONB(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(
                ["organization_id", "chatbot_id"],
                ["chatbots.organization_id", "chatbots.id"],
                ondelete="CASCADE",
            ),
            sa.UniqueConstraint("organization_id", "id"),
            sa.UniqueConstraint("organization_id", "chatbot_id", "version"),
        )
        op.create_foreign_key(
            "fk_chatbots_published_version",
            "chatbots",
            "chatbot_versions",
            ["organization_id", "published_version_id"],
            ["organization_id", "id"],
        )
        op.create_table(
            "chatbot_knowledge_bases",
            sa.Column("organization_id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("chatbot_version_id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("knowledge_base_id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.ForeignKeyConstraint(
                ["organization_id", "chatbot_version_id"],
                ["chatbot_versions.organization_id", "chatbot_versions.id"],
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["organization_id", "knowledge_base_id"],
                ["knowledge_bases.organization_id", "knowledge_bases.id"],
                ondelete="CASCADE",
            ),
        )
        op.create_table(
            "deployments",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("chatbot_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("public_key", sa.String(64), nullable=False, unique=True),
            sa.Column("status", sa.String(24), server_default="active", nullable=False),
            sa.Column(
                "allowed_origins",
                postgresql.JSONB(),
                server_default=sa.text("'[]'::jsonb"),
                nullable=False,
            ),
            sa.Column(
                "configuration",
                postgresql.JSONB(),
                server_default=sa.text("'{}'::jsonb"),
                nullable=False,
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(
                ["organization_id", "chatbot_id"],
                ["chatbots.organization_id", "chatbots.id"],
                ondelete="CASCADE",
            ),
            sa.UniqueConstraint("organization_id", "id"),
        )
        op.create_table(
            "deployment_knowledge_bases",
            sa.Column("organization_id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("deployment_id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("knowledge_base_id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.ForeignKeyConstraint(
                ["organization_id", "deployment_id"],
                ["deployments.organization_id", "deployments.id"],
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["organization_id", "knowledge_base_id"],
                ["knowledge_bases.organization_id", "knowledge_bases.id"],
                ondelete="CASCADE",
            ),
        )
        op.create_table(
            "usage_limits",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("deployment_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("monthly_request_limit", sa.Integer(), server_default="1000", nullable=False),
            sa.Column(
                "monthly_token_limit", sa.Integer(), server_default="1000000", nullable=False
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(
                ["organization_id", "deployment_id"],
                ["deployments.organization_id", "deployments.id"],
                ondelete="CASCADE",
            ),
            sa.UniqueConstraint("organization_id", "deployment_id"),
        )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        + ", ".join(APPLICATION_TABLES)
        + " TO ragbot_app"
    )


def downgrade() -> None:
    op.drop_constraint("fk_chatbots_published_version", "chatbots", type_="foreignkey")
    op.drop_table("usage_limits")
    op.drop_table("deployment_knowledge_bases")
    op.drop_table("deployments")
    op.drop_table("chatbot_knowledge_bases")
    op.drop_table("chatbot_versions")
    op.drop_table("chatbots")
