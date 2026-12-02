"""Accounting: chart of accounts, journal (append-only) and expenses (owner, 2026-12-02; M13).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-02 12:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

# code, Arabic, English, type, system key, expense category
CHART = [
    ("1100", "النقدية في الصندوق", "Cash on hand", "asset", "cash", False),
    (
        "1110",
        "مدفوعات مدى والبطاقات تحت التسوية",
        "Mada and card payments to settle",
        "asset",
        "card",
        False,
    ),
    ("1120", "الحساب البنكي", "Bank account", "asset", "bank", False),
    ("1200", "ذمم المرضى", "Patient receivables", "asset", "patient_ar", False),
    ("1210", "ذمم شركات التأمين", "Insurance receivables", "asset", "insurance_ar", False),
    ("1300", "ضريبة القيمة المضافة على المشتريات", "Input VAT", "asset", "input_vat", False),
    ("1400", "مصروفات مدفوعة مقدمًا", "Prepaid expenses", "asset", None, False),
    ("1500", "الأجهزة والمعدات الطبية", "Medical equipment", "asset", None, False),
    ("1510", "الأثاث والتجهيزات", "Furniture and fit-out", "asset", None, False),
    ("1590", "مجمع الإهلاك", "Accumulated depreciation", "asset", None, False),
    ("2100", "الموردون", "Suppliers", "liability", "suppliers", False),
    ("2200", "ضريبة القيمة المضافة على المبيعات", "Output VAT", "liability", "output_vat", False),
    (
        "2210",
        "ضريبة القيمة المضافة المستحقة للهيئة",
        "VAT due to ZATCA",
        "liability",
        "vat_due",
        False,
    ),
    ("2300", "رواتب مستحقة", "Salaries payable", "liability", "salaries_payable", False),
    ("2310", "التأمينات الاجتماعية المستحقة", "GOSI payable", "liability", "gosi_payable", False),
    (
        "2320",
        "مخصص مكافأة نهاية الخدمة",
        "End-of-service provision",
        "liability",
        "eosb_provision",
        False,
    ),
    ("2400", "دفعات المرضى المقدمة", "Patient deposits", "liability", "patient_deposits", False),
    ("3100", "رأس المال", "Owner's capital", "equity", "capital", False),
    ("3200", "المسحوبات الشخصية", "Owner's drawings", "equity", "drawings", False),
    ("3300", "الأرباح المبقاة", "Retained earnings", "equity", "retained_earnings", False),
    ("4100", "إيرادات الخدمات الطبية", "Medical services revenue", "revenue", "revenue", False),
    ("4900", "إيرادات أخرى", "Other income", "revenue", None, False),
    ("5100", "الرواتب والأجور", "Salaries and wages", "expense", "salaries_exp", False),
    ("5110", "عمولات الأطباء", "Doctor commissions", "expense", "commission_exp", False),
    (
        "5120",
        "التأمينات الاجتماعية (حصة المنشأة)",
        "GOSI (employer's share)",
        "expense",
        "gosi_exp",
        False,
    ),
    ("5130", "مكافأة نهاية الخدمة", "End-of-service benefits", "expense", "eosb_exp", False),
    ("5200", "الإيجار", "Rent", "expense", None, True),
    ("5210", "الكهرباء والماء", "Electricity and water", "expense", None, True),
    ("5220", "الهاتف والإنترنت", "Phone and internet", "expense", None, True),
    ("5230", "المختبرات", "Lab work", "expense", None, True),
    ("5240", "المستلزمات والمواد الطبية", "Medical supplies and materials", "expense", None, True),
    ("5250", "الصيانة", "Maintenance", "expense", None, True),
    ("5260", "الرسوم الحكومية والتراخيص", "Government fees and licences", "expense", None, True),
    ("5270", "التسويق والإعلان", "Marketing", "expense", None, True),
    ("5280", "الرسوم البنكية", "Bank charges", "expense", "bank_charges", True),
    ("5290", "الإهلاك", "Depreciation", "expense", None, False),
    ("5300", "النظافة والضيافة", "Cleaning and hospitality", "expense", None, True),
    ("5900", "مصروفات أخرى", "Other expenses", "expense", None, True),
]

GRANT = ("accounting.view", "accounting.edit")


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("code", sa.String(10), nullable=False, unique=True),
        sa.Column("name_ar", sa.String(150), nullable=False),
        sa.Column("name_en", sa.String(150), server_default="", nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("system_key", sa.String(40), unique=True),
        sa.Column("is_expense_category", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "type IN ('asset','liability','equity','revenue','expense')", name="ck_account_type"
        ),
    )
    op.create_table(
        "journal_entries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("entry_no", sa.String(30), nullable=False, unique=True),
        sa.Column("entry_date", sa.Date(), nullable=False, index=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("source_id", sa.BigInteger()),
        sa.Column("reverses_id", sa.BigInteger(), sa.ForeignKey("journal_entries.id"), unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            "source IN ('manual','opening','invoice','credit_note','receipt','expense',"
            "'transfer','payroll')",
            name="ck_journal_source",
        ),
    )
    op.create_index(
        "ux_journal_source",
        "journal_entries",
        ["source", "source_id"],
        unique=True,
        postgresql_where=sa.text("source_id IS NOT NULL AND reverses_id IS NULL"),
    )
    op.create_table(
        "journal_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "entry_id",
            sa.BigInteger(),
            sa.ForeignKey("journal_entries.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("account_id", sa.BigInteger(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("debit", sa.Numeric(12, 2), server_default="0", nullable=False),
        sa.Column("credit", sa.Numeric(12, 2), server_default="0", nullable=False),
        sa.Column("memo", sa.Text(), server_default="", nullable=False),
        sa.Column("patient_id", sa.BigInteger(), sa.ForeignKey("patients.id")),
        sa.Column("doctor_id", sa.BigInteger(), sa.ForeignKey("doctors.id")),
        sa.CheckConstraint(
            "debit >= 0 AND credit >= 0 AND (debit = 0) <> (credit = 0)", name="ck_journal_side"
        ),
    )
    op.create_index("ix_journal_lines_account", "journal_lines", ["account_id", "entry_id"])
    op.create_table(
        "expenses",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("expense_date", sa.Date(), nullable=False, index=True),
        sa.Column("account_id", sa.BigInteger(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("paid_from_id", sa.BigInteger(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("supplier_name", sa.String(200), server_default="", nullable=False),
        sa.Column("supplier_vat_no", sa.String(15), server_default="", nullable=False),
        sa.Column("supplier_invoice_no", sa.String(50), server_default="", nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("net", sa.Numeric(12, 2), nullable=False),
        sa.Column("vat", sa.Numeric(12, 2), server_default="0", nullable=False),
        sa.Column("total", sa.Numeric(12, 2), nullable=False),
        sa.Column("entry_id", sa.BigInteger(), sa.ForeignKey("journal_entries.id")),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("cancel_reason", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "net >= 0 AND vat >= 0 AND total = net + vat AND total > 0", name="ck_exp"
        ),
    )
    # The journal is append-only, like issued invoices (the trigger function exists since 0009).
    for t in ("journal_entries", "journal_lines"):
        op.execute(
            f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON {t} "
            "FOR EACH STATEMENT EXECUTE FUNCTION issued_document_immutable()"
        )
    accounts = sa.table(
        "accounts",
        sa.column("code"),
        sa.column("name_ar"),
        sa.column("name_en"),
        sa.column("type"),
        sa.column("system_key"),
        sa.column("is_expense_category"),
    )
    op.bulk_insert(
        accounts,
        [
            {
                "code": c,
                "name_ar": ar,
                "name_en": en,
                "type": t,
                "system_key": k,
                "is_expense_category": cat,
            }
            for c, ar, en, t, k, cat in CHART
        ],
    )
    # Admin, the manager and the accountant get the accounting screens.
    for perm in GRANT:
        op.execute(
            "INSERT INTO role_permissions (role_id, permission) "
            f"SELECT id, '{perm}' FROM roles WHERE key IN ('admin', 'manager', 'cashier') "
            "ON CONFLICT DO NOTHING"
        )


def downgrade() -> None:
    for perm in GRANT:
        op.execute(f"DELETE FROM role_permissions WHERE permission = '{perm}'")
    for t in ("journal_entries", "journal_lines"):
        op.execute(f"DROP TRIGGER IF EXISTS {t}_immutable ON {t}")
    op.drop_table("expenses")
    op.drop_table("journal_lines")
    op.drop_index("ux_journal_source", table_name="journal_entries")
    op.drop_table("journal_entries")
    op.drop_table("accounts")
