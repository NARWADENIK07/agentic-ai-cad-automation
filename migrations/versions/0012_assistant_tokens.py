"""assistant tokens, and which assistant proposed a request (F58)

Only the SHA-256 of a token is stored. ``agent_requests.assistant_token_id`` is null for a request that a person made.

Revision ID: 0012
Revises: 0011
"""

from alembic import op
import sqlalchemy as sa


revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_tokens",
        sa.Column("id", sa.String(length=48), primary_key=True),
        sa.Column(
            "user_id", sa.String(length=48), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column(
            "organization_id",
            sa.String(length=48),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("secret_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("expires_at", sa.String(length=40), nullable=False),
        sa.Column("revoked_at", sa.String(length=40), nullable=True),
        sa.Column("last_used_at", sa.String(length=40), nullable=True),
    )
    op.create_index("ix_assistant_tokens_user_id", "assistant_tokens", ["user_id"])
    # No foreign key: adding one would rebuild the table on SQLite, and tokens are revoked, never deleted.
    op.add_column(
        "agent_requests",
        sa.Column("assistant_token_id", sa.String(length=48), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_requests", "assistant_token_id")
    op.drop_table("assistant_tokens")
