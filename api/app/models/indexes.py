"""Indexes for the columns the screens and reports filter or look up by, beyond the ones declared
with each model (found by checking every foreign key without an index against the queries,
2026-12-30). Audit columns (created_by, updated_by, ...) are only read with their row: no index."""

from sqlalchemy import Index

from .accounting import JournalLine, PayrollLine
from .appointments import WaitingListEntry
from .billing import PaymentOrder, Quotation
from .clinical import LabRequest, MedicalReport, Prescription
from .dental import DentalVisit, ToothFinding
from .ledger import Invoice

INDEXES = [
    # A doctor's own invoices, bills and quotations (doctor scope, doctor reports).
    Index("ix_invoices_doctor_issued", Invoice.doctor_id, Invoice.issued_at),
    Index("ix_payment_orders_doctor_id", PaymentOrder.doctor_id),
    Index("ix_quotations_doctor_id", Quotation.doctor_id),
    # Corrections: which invoice corrects which (invoice and bill pages, lists).
    Index("ix_invoices_corrects_invoice_id", Invoice.corrects_invoice_id),
    Index("ix_payment_orders_corrects_invoice_id", PaymentOrder.corrects_invoice_id),
    # The bill made from a quotation (quotation list and page).
    Index("ix_payment_orders_quotation_id", PaymentOrder.quotation_id),
    # A visit's documents, and a doctor's visits.
    Index("ix_dental_visits_doctor_at", DentalVisit.doctor_id, DentalVisit.visit_at),
    Index("ix_dental_visits_appointment_id", DentalVisit.appointment_id),
    Index("ix_prescriptions_visit_id", Prescription.visit_id),
    Index("ix_lab_requests_visit_id", LabRequest.visit_id),
    Index("ix_medical_reports_visit_id", MedicalReport.visit_id),
    Index("ix_tooth_findings_visit_id", ToothFinding.visit_id),
    # Payroll history of an employee (carry-over, end of service), patient lines in the books.
    Index("ix_payroll_lines_employee_id", PayrollLine.employee_id),
    Index("ix_journal_lines_patient_id", JournalLine.patient_id),
    Index("ix_waiting_list_appointment_id", WaitingListEntry.appointment_id),
]
