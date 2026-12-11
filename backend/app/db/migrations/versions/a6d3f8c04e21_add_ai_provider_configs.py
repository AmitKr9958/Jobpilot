"""Add per-user AI provider configurations and task routing.

Revision ID: a6d3f8c04e21
Revises: f5c2e8a91d03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "a6d3f8c04e21"
down_revision = "f5c2e8a91d03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_provider_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False, server_default="openai"),
        sa.Column("base_url", sa.String(1024), nullable=False),
        sa.Column("chat_path", sa.String(128), nullable=False, server_default="/chat/completions"),
        sa.Column("models_path", sa.String(128), nullable=True, server_default="/models"),
        sa.Column("encrypted_api_key", sa.Text(), nullable=True),
        sa.Column("default_model", sa.String(256), nullable=False, server_default=""),
        sa.Column("available_models_json", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("last_test_status", sa.String(32), nullable=True),
        sa.Column("last_test_error", sa.String(500), nullable=True),
        sa.Column("last_tested_at", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ai_provider_configs_user_id", "ai_provider_configs", ["user_id"])
    op.create_index("ix_ai_provider_configs_is_deleted", "ai_provider_configs", ["is_deleted"])

    op.create_table(
        "ai_routing_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task", sa.String(64), nullable=False),
        sa.Column("provider_config_id", sa.Integer(), sa.ForeignKey("ai_provider_configs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("model", sa.String(256), nullable=False),
        sa.Column("fallback_provider_config_id", sa.Integer(), sa.ForeignKey("ai_provider_configs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("fallback_model", sa.String(256), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "task", name="uq_ai_routing_user_task"),
    )
    op.create_index("ix_ai_routing_rules_user_id", "ai_routing_rules", ["user_id"])
    op.create_index("ix_ai_routing_rules_is_deleted", "ai_routing_rules", ["is_deleted"])


def downgrade() -> None:
    op.drop_table("ai_routing_rules")
    op.drop_table("ai_provider_configs")
