"""Payroll: employees, monthly payroll runs, materials cost on bill lines (owner, 2026-12-02; M13b).

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-02 15:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

MONEY = sa.Numeric(12, 2)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    ]


def _money(name: str) -> sa.Column:
    return sa.Column(name, MONEY, server_default="0", nullable=False)


def upgrade() -> None:
    op.add_column("draft_lines", sa.Column("material_cost", MONEY))
    op.create_table(
        "employees",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("name_ar", sa.String(150), nullable=False),
        sa.Column("name_en", sa.String(150), server_default="", nullable=False),
        sa.Column("national_id", sa.String(10), server_default="", nullable=False),
        sa.Column("nationality", sa.String(2), server_default="", nullable=False),
        sa.Column("job_title", sa.String(100), server_default="", nullable=False),
        sa.Column("doctor_id", sa.BigInteger(), sa.ForeignKey("doctors.id"), unique=True),
        sa.Column("join_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("monthly_salary", MONEY, nullable=False),
        sa.Column("gosi_wage", MONEY, nullable=False),
        sa.Column("gosi_scheme", sa.String(5), server_default="new", nullable=False),
        sa.Column("commission_materials", sa.String(10), server_default="clinic", nullable=False),
        sa.Column("bank_name", sa.String(100), server_default="", nullable=False),
        sa.Column("iban", sa.String(34), server_default="", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        *_stamps(),
        sa.CheckConstraint("monthly_salary >= 0 AND gosi_wage >= 0", name="ck_emp_amounts"),
        sa.CheckConstraint("gosi_scheme IN ('old','new','none')", name="ck_emp_gosi"),
        sa.CheckConstraint(
            "commission_materials IN ('clinic','shared','doctor')", name="ck_emp_materials"
        ),
    )
    op.create_table(
        "payroll_runs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), server_default="draft", nullable=False),
        sa.Column("entry_id", sa.BigInteger(), sa.ForeignKey("journal_entries.id")),
        sa.Column("paid_entry_id", sa.BigInteger(), sa.ForeignKey("journal_entries.id")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("approved_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("paid_on", sa.Date()),
        *_stamps(),
        sa.CheckConstraint("status IN ('draft','approved','paid')", name="ck_payroll_status"),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name="ck_payroll_month"),
    )
    op.create_index("ux_payroll_month", "payroll_runs", ["year", "month"], unique=True)
    op.create_table(
        "payroll_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "run_id",
            sa.BigInteger(),
            sa.ForeignKey("payroll_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("employee_id", sa.BigInteger(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("salary", MONEY, nullable=False),
        _money("collected"),
        _money("materials"),
        _money("commission_calc"),
        _money("carry_in"),
        _money("commission"),
        _money("carry_out"),
        _money("adjustment"),
        sa.Column("adjustment_note", sa.Text(), server_default="", nullable=False),
        _money("gosi_employee"),
        _money("gosi_employer"),
        _money("eosb_accrual"),
        _money("net_pay"),
    )
    op.create_index("ux_payroll_line", "payroll_lines", ["run_id", "employee_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ux_payroll_line", table_name="payroll_lines")
    op.drop_table("payroll_lines")
    op.drop_index("ux_payroll_month", table_name="payroll_runs")
    op.drop_table("payroll_runs")
    op.drop_table("employees")
    op.drop_column("draft_lines", "material_cost")
