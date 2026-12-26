"""model policy of a project and the ledger of model calls (F36)

``llm_calls`` holds counts, costs and outcomes, never a prompt or an answer.

Revision ID: 0010
Revises: 0009
"""

from alembic import op
import sqlalchemy as sa


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_settings",
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            primary_key=True,
        ),
        sa.Column("llm_policy", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
    )
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=48), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("is_local", sa.Boolean(), nullable=False),
        sa.Column("step", sa.String(length=64), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_microusd", sa.BigInteger(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index(
        "ix_llm_calls_project_created", "llm_calls", ["project_id", "created_at"]
    )
    op.create_index("ix_llm_calls_request_id", "llm_calls", ["request_id"])


def downgrade() -> None:
    op.drop_table("llm_calls")
    op.drop_table("project_settings")
