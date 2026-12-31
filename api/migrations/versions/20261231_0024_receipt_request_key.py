"""A payment or credit note sent twice is recorded once.

Revision ID: 0024
Revises: 0023
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("receipts", sa.Column("request_key", sa.Uuid(), nullable=True))
    op.create_unique_constraint("uq_receipts_request_key", "receipts", ["request_key"])
    op.add_column("credit_notes", sa.Column("request_key", sa.Uuid(), nullable=True))
    op.create_unique_constraint("uq_credit_notes_request_key", "credit_notes", ["request_key"])


def downgrade() -> None:
    op.drop_constraint("uq_credit_notes_request_key", "credit_notes", type_="unique")
    op.drop_column("credit_notes", "request_key")
    op.drop_constraint("uq_receipts_request_key", "receipts", type_="unique")
    op.drop_column("receipts", "request_key")
