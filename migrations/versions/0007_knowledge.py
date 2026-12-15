"""project knowledge documents and rule packs (F26)

Revision ID: 0007
Revises: 0006
"""

from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("embedder_id", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("deleted_at", sa.String(length=40), nullable=True),
    )
    op.create_index(
        "ix_knowledge_documents_project_id", "knowledge_documents", ["project_id"]
    )
    op.create_index("ix_knowledge_documents_sha256", "knowledge_documents", ["sha256"])
    op.create_table(
        "rule_packs",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            nullable=False,
        ),
        sa.Column("pack_id", sa.String(length=60), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("rule_count", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_rule_packs_project_id", "rule_packs", ["project_id"])
    op.create_index("ix_rule_packs_pack_id", "rule_packs", ["pack_id"])


def downgrade() -> None:
    op.drop_table("rule_packs")
    op.drop_table("knowledge_documents")
