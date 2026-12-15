"""workflows, batch runs, batch items, deferred job start (F27)

Revision ID: 0008
Revises: 0007
"""

from alembic import op
import sqlalchemy as sa


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("row_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("origin", sa.String(length=16), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("source_request_id", sa.String(length=48), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("deleted_at", sa.String(length=40), nullable=True),
        sa.UniqueConstraint(
            "project_id", "id", "version", name="uq_workflows_project_id"
        ),
    )
    op.create_index("ix_workflows_id", "workflows", ["id"])
    op.create_index("ix_workflows_project_id", "workflows", ["project_id"])
    op.create_table(
        "batch_runs",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            nullable=False,
        ),
        sa.Column("workflow_id", sa.String(length=48), nullable=False),
        sa.Column("workflow_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("stop_on_first_failure", sa.Boolean(), nullable=False),
        sa.Column("batch_hash", sa.String(length=64), nullable=False),
        sa.Column("adapter_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.String(length=48), nullable=True),
        sa.Column("run_at", sa.String(length=40), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("confirmed_by", sa.String(length=64), nullable=True),
        sa.Column("confirmed_at", sa.String(length=40), nullable=True),
        sa.Column("finished_at", sa.String(length=40), nullable=True),
    )
    op.create_index("ix_batch_runs_project_id", "batch_runs", ["project_id"])
    op.create_index("ix_batch_runs_workflow_id", "batch_runs", ["workflow_id"])
    op.create_table(
        "batch_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "project_id",
            sa.String(length=48),
            sa.ForeignKey("projects.id"),
            nullable=False,
        ),
        sa.Column("batch_id", sa.String(length=48), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("plan_hash", sa.String(length=64), nullable=False),
        sa.Column("document_name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("revision_id", sa.String(length=48), nullable=True),
        sa.Column("validation_status", sa.String(length=8), nullable=True),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.String(length=40), nullable=True),
        sa.Column("finished_at", sa.String(length=40), nullable=True),
        sa.UniqueConstraint("batch_id", "idx", name="uq_batch_items_batch_id"),
    )
    op.create_index("ix_batch_items_project_id", "batch_items", ["project_id"])
    op.create_index("ix_batch_items_batch_id", "batch_items", ["batch_id"])
    with op.batch_alter_table("execution_jobs") as batch:
        batch.add_column(sa.Column("not_before", sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("execution_jobs") as batch:
        batch.drop_column("not_before")
    op.drop_table("batch_items")
    op.drop_table("batch_runs")
    op.drop_table("workflows")
