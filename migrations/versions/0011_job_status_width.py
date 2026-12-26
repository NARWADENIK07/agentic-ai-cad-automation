"""a job status of up to 32 characters (F36-PG-STATUS)

``approval_required`` (17) and ``needs_clarification`` (19) did not fit into 16 characters. PostgreSQL refused them, so
no request could wait for a person; SQLite does not check the length.

The downgrade is refused by PostgreSQL while a job has one of these statuses. Nothing is cut.

Revision ID: 0011
Revises: 0010
"""

from alembic import op
import sqlalchemy as sa


revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def _foreign_keys(on: bool) -> None:
    """SQLite ignores this pragma inside a transaction, so it runs outside of one."""
    with op.get_context().autocommit_block():
        op.execute(f"PRAGMA foreign_keys={'ON' if on else 'OFF'}")


def _resize(old: int, new: int) -> None:
    """SQLite cannot change a column: the table is copied, dropped and renamed. ``job_events`` points to it, so the
    foreign keys rest meanwhile, and every link is checked before the copy is kept."""
    sqlite = op.get_bind().dialect.name == "sqlite"
    if sqlite:
        _foreign_keys(False)
    try:
        _alter(old, new)
        if sqlite and op.get_bind().exec_driver_sql("PRAGMA foreign_key_check").first():
            raise RuntimeError("a job event lost its job; the change is taken back")
    finally:
        if sqlite:
            _foreign_keys(True)


def _alter(old: int, new: int) -> None:
    with op.batch_alter_table("execution_jobs") as batch:
        batch.alter_column(
            "status",
            existing_type=sa.String(length=old),
            type_=sa.String(length=new),
            existing_nullable=False,
        )


def upgrade() -> None:
    _resize(16, 32)


def downgrade() -> None:
    _resize(32, 16)
