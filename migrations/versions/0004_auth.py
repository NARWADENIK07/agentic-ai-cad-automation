"""authentication: password hash, sessions, security events; role `member` becomes `engineer` (F14)

Revision ID: 0004
Revises: 0003
"""

from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column("password_hash", sa.String(length=255), nullable=True)
        )
    op.execute("UPDATE memberships SET role = 'engineer' WHERE role = 'member'")
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "user_id", sa.String(length=48), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("refresh_hash", sa.String(length=64), nullable=False),
        sa.Column("previous_refresh_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("last_used_at", sa.String(length=40), nullable=False),
        sa.Column("expires_at", sa.String(length=40), nullable=False),
        sa.Column("revoked_at", sa.String(length=40), nullable=True),
        sa.Column("revoked_reason", sa.String(length=32), nullable=True),
        sa.UniqueConstraint("refresh_hash", name="uq_auth_sessions_refresh_hash"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table(
        "auth_events",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("user_id", sa.String(length=48), nullable=True),
        sa.Column("on_project", sa.String(length=48), nullable=True),
        sa.Column("client", sa.String(length=64), nullable=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("timestamp", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_auth_events_kind", "auth_events", ["kind"])
    op.create_index("ix_auth_events_user_id", "auth_events", ["user_id"])


def downgrade() -> None:
    op.drop_table("auth_events")
    op.drop_table("auth_sessions")
    op.execute(
        "UPDATE memberships SET role = 'member' WHERE role IN ('engineer', 'reviewer')"
    )
    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_hash")
