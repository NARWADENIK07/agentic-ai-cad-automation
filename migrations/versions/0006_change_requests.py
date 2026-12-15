"""change requests and impact reports: base and result revisions, decision, report hash (F21)

Revision ID: 0006
Revises: 0005
"""

from alembic import op
import sqlalchemy as sa


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "change_requests",
        sa.Column("base_revision_id", sa.String(length=48), nullable=True),
    )
    op.add_column(
        "change_requests",
        sa.Column("result_revision_id", sa.String(length=48), nullable=True),
    )
    op.add_column(
        "change_requests", sa.Column("decided_by", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "change_requests", sa.Column("decided_at", sa.String(length=40), nullable=True)
    )
    op.add_column("change_requests", sa.Column("error", sa.JSON(), nullable=True))
    op.add_column(
        "impact_reports", sa.Column("report_hash", sa.String(length=80), nullable=True)
    )
    op.add_column(
        "cad_revisions",
        sa.Column("change_request_id", sa.String(length=48), nullable=True),
    )
    op.create_index(
        "ix_cad_revisions_change_request_id", "cad_revisions", ["change_request_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_cad_revisions_change_request_id", table_name="cad_revisions")
    with op.batch_alter_table("cad_revisions") as batch:
        batch.drop_column("change_request_id")
    with op.batch_alter_table("impact_reports") as batch:
        batch.drop_column("report_hash")
    with op.batch_alter_table("change_requests") as batch:
        batch.drop_column("error")
        batch.drop_column("decided_at")
        batch.drop_column("decided_by")
        batch.drop_column("result_revision_id")
        batch.drop_column("base_revision_id")
