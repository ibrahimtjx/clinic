"""Forget failed sign-ins older than the lockout period; wrong PINs lock only the PIN.

Revision ID: 0023
Revises: 0022
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_failed_login_at", sa.DateTime(timezone=True)))
    op.add_column(
        "users",
        sa.Column("pin_failed_logins", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("users", sa.Column("pin_locked_until", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("users", "pin_locked_until")
    op.drop_column("users", "pin_failed_logins")
    op.drop_column("users", "last_failed_login_at")
