"""Indexes for the lookups the screens and reports make (checks and optimizations, 2026-12-30).

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-30 11:50:29.273470
"""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_dental_visits_appointment_id", "dental_visits", ["appointment_id"], unique=False
    )
    op.create_index(
        "ix_dental_visits_doctor_at", "dental_visits", ["doctor_id", "visit_at"], unique=False
    )
    op.create_index(
        "ix_invoices_corrects_invoice_id", "invoices", ["corrects_invoice_id"], unique=False
    )
    op.create_index(
        "ix_invoices_doctor_issued", "invoices", ["doctor_id", "issued_at"], unique=False
    )
    op.create_index("ix_journal_lines_patient_id", "journal_lines", ["patient_id"], unique=False)
    op.create_index("ix_lab_requests_visit_id", "lab_requests", ["visit_id"], unique=False)
    op.create_index("ix_medical_reports_visit_id", "medical_reports", ["visit_id"], unique=False)
    op.create_index(
        "ix_payment_orders_corrects_invoice_id",
        "payment_orders",
        ["corrects_invoice_id"],
        unique=False,
    )
    op.create_index("ix_payment_orders_doctor_id", "payment_orders", ["doctor_id"], unique=False)
    op.create_index(
        "ix_payment_orders_quotation_id", "payment_orders", ["quotation_id"], unique=False
    )
    op.create_index("ix_payroll_lines_employee_id", "payroll_lines", ["employee_id"], unique=False)
    op.create_index("ix_prescriptions_visit_id", "prescriptions", ["visit_id"], unique=False)
    op.create_index("ix_quotations_doctor_id", "quotations", ["doctor_id"], unique=False)
    op.create_index("ix_tooth_findings_visit_id", "tooth_findings", ["visit_id"], unique=False)
    op.create_index(
        "ix_waiting_list_appointment_id", "waiting_list", ["appointment_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_waiting_list_appointment_id", table_name="waiting_list")
    op.drop_index("ix_tooth_findings_visit_id", table_name="tooth_findings")
    op.drop_index("ix_quotations_doctor_id", table_name="quotations")
    op.drop_index("ix_prescriptions_visit_id", table_name="prescriptions")
    op.drop_index("ix_payroll_lines_employee_id", table_name="payroll_lines")
    op.drop_index("ix_payment_orders_quotation_id", table_name="payment_orders")
    op.drop_index("ix_payment_orders_doctor_id", table_name="payment_orders")
    op.drop_index("ix_payment_orders_corrects_invoice_id", table_name="payment_orders")
    op.drop_index("ix_medical_reports_visit_id", table_name="medical_reports")
    op.drop_index("ix_lab_requests_visit_id", table_name="lab_requests")
    op.drop_index("ix_journal_lines_patient_id", table_name="journal_lines")
    op.drop_index("ix_invoices_doctor_issued", table_name="invoices")
    op.drop_index("ix_invoices_corrects_invoice_id", table_name="invoices")
    op.drop_index("ix_dental_visits_doctor_at", table_name="dental_visits")
    op.drop_index("ix_dental_visits_appointment_id", table_name="dental_visits")
