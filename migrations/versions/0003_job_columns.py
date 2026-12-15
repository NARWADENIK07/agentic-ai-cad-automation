"""job state: kind, command, result, error, timeout, cancel flag, worker, start/finish times

Revision ID: 0003
Revises: 0002
"""

from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("execution_jobs") as batch:
        batch.add_column(
            sa.Column(
                "kind",
                sa.String(length=32),
                nullable=False,
                server_default="agent_request",
            )
        )
        batch.add_column(
            sa.Column("command", sa.JSON(), nullable=False, server_default="{}")
        )
        batch.add_column(sa.Column("result", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("error", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("timeout_seconds", sa.Float(), nullable=True))
        batch.add_column(
            sa.Column(
                "cancel_requested",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch.add_column(sa.Column("worker_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("started_at", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("finished_at", sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("execution_jobs") as batch:
        for column in (
            "finished_at",
            "started_at",
            "worker_id",
            "cancel_requested",
            "timeout_seconds",
            "error",
            "result",
            "command",
            "kind",
        ):
            batch.drop_column(column)
