"""document type, drawing specs, revision links (F33)

Every existing document becomes ``unknown``: an uploaded ``.FCStd`` may hold a part, an assembly or a drawing,
and the rows do not say which. No CAD file is opened here.

The column is added and dropped with plain SQL that SQLite (3.35 or newer) and PostgreSQL both run in place.
``batch_alter_table`` would rebuild ``cad_documents`` on SQLite while ``cad_revisions`` points at it.

Revision ID: 0009
Revises: 0008
"""

from alembic import op
import sqlalchemy as sa


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def _id(name: str, target: str) -> sa.Column:
    return sa.Column(
        name, sa.String(length=48), sa.ForeignKey(f"{target}.id"), nullable=False
    )


def upgrade() -> None:
    op.execute(
        "ALTER TABLE cad_documents ADD COLUMN document_type VARCHAR(16) DEFAULT 'unknown' NOT NULL "
        "CONSTRAINT ck_cad_documents_document_type "
        "CHECK (document_type IN ('part', 'drawing', 'assembly', 'unknown'))"
    )
    op.create_table(
        "drawing_specs",
        sa.Column("id", sa.String(length=48), primary_key=True),
        _id("project_id", "projects"),
        _id("document_id", "cad_documents"),
        _id("revision_id", "cad_revisions"),
        _id("source_document_id", "cad_documents"),
        _id("source_revision_id", "cad_revisions"),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("standard", sa.String(length=8), nullable=False),
        sa.Column("projection", sa.String(length=16), nullable=False),
        sa.Column("sheet", sa.String(length=16), nullable=False),
        sa.Column("scale_text", sa.String(length=16), nullable=False),
        sa.Column("spec", sa.JSON(), nullable=False),
        sa.Column("spec_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.UniqueConstraint("revision_id", name="uq_drawing_specs_revision_id"),
    )
    op.create_index("ix_drawing_specs_project_id", "drawing_specs", ["project_id"])
    op.create_index("ix_drawing_specs_document_id", "drawing_specs", ["document_id"])
    op.create_index(
        "ix_drawing_specs_project_source",
        "drawing_specs",
        ["project_id", "source_document_id"],
    )
    op.create_table(
        "revision_links",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        _id("project_id", "projects"),
        _id("revision_id", "cad_revisions"),
        _id("target_revision_id", "cad_revisions"),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("target_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.UniqueConstraint(
            "revision_id",
            "target_revision_id",
            "kind",
            name="uq_revision_links_revision_id",
        ),
    )
    op.create_index("ix_revision_links_project_id", "revision_links", ["project_id"])
    op.create_index(
        "ix_revision_links_target_revision_id",
        "revision_links",
        ["target_revision_id"],
    )


def downgrade() -> None:
    """Documents, revisions and files stay; drawings lose their type, their spec and their link."""
    op.drop_table("revision_links")
    op.drop_table("drawing_specs")
    op.execute("ALTER TABLE cad_documents DROP COLUMN document_type")
