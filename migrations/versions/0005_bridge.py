"""local CAD bridge: pairing codes, devices, sessions (F19)

Revision ID: 0005
Revises: 0004
"""

from alembic import op
import sqlalchemy as sa


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bridge_pairings",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "user_id", sa.String(length=48), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("expires_at", sa.String(length=40), nullable=False),
        sa.Column("used_at", sa.String(length=40), nullable=True),
        sa.Column("device_id", sa.String(length=32), nullable=True),
        sa.UniqueConstraint("code_hash", name="uq_bridge_pairings_code_hash"),
    )
    op.create_index("ix_bridge_pairings_user_id", "bridge_pairings", ["user_id"])
    op.create_table(
        "bridge_devices",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "user_id", sa.String(length=48), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("platform", sa.String(length=40), nullable=False),
        sa.Column("secret_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("expires_at", sa.String(length=40), nullable=False),
        sa.Column("revoked_at", sa.String(length=40), nullable=True),
        sa.Column("last_seen_at", sa.String(length=40), nullable=True),
        sa.Column("info", sa.JSON(), nullable=False),
        sa.UniqueConstraint("secret_hash", name="uq_bridge_devices_secret_hash"),
    )
    op.create_index("ix_bridge_devices_user_id", "bridge_devices", ["user_id"])
    op.create_table(
        "bridge_sessions",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "device_id",
            sa.String(length=32),
            sa.ForeignKey("bridge_devices.id"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.String(length=48), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("client", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.String(length=40), nullable=False),
        sa.Column("ended_at", sa.String(length=40), nullable=True),
        sa.Column("end_reason", sa.String(length=40), nullable=True),
    )
    op.create_index("ix_bridge_sessions_device_id", "bridge_sessions", ["device_id"])
    op.create_index("ix_bridge_sessions_user_id", "bridge_sessions", ["user_id"])


def downgrade() -> None:
    op.drop_table("bridge_sessions")
    op.drop_table("bridge_devices")
    op.drop_table("bridge_pairings")
