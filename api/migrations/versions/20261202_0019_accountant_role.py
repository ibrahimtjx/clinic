"""The cashier role becomes the accountant: reception takes the money, the accountant corrects
invoices and does the rest (owner, 2026-12-02).

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-02 10:00:00
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

OLD = ("المحاسب / أمين الصندوق", "Cashier / Accountant")
NEW = ("المحاسب", "Accountant")
ROLE = "(SELECT id FROM roles WHERE key = 'cashier')"


def _names(src: tuple[str, str], dst: tuple[str, str]) -> None:
    # Only names still at the default change; names the clinic typed in Roles are kept.
    op.execute(
        f"UPDATE roles SET name_ar = '{dst[0]}' WHERE key = 'cashier' AND name_ar = '{src[0]}'"
    )
    op.execute(
        f"UPDATE roles SET name_en = '{dst[1]}' WHERE key = 'cashier' AND name_en = '{src[1]}'"
    )


def upgrade() -> None:
    _names(OLD, NEW)
    op.execute(
        "INSERT INTO role_permissions (role_id, permission) "
        "SELECT id, 'invoice.correct' FROM roles WHERE key = 'cashier' ON CONFLICT DO NOTHING"
    )
    op.execute(
        f"DELETE FROM role_permissions WHERE permission = 'payment.collect' AND role_id IN {ROLE}"
    )


def downgrade() -> None:
    op.execute(
        "INSERT INTO role_permissions (role_id, permission) "
        "SELECT id, 'payment.collect' FROM roles WHERE key = 'cashier' ON CONFLICT DO NOTHING"
    )
    op.execute(
        f"DELETE FROM role_permissions WHERE permission = 'invoice.correct' AND role_id IN {ROLE}"
    )
    _names(NEW, OLD)
