"""Payroll (M13b, owner 2026-12-02): monthly salaries, doctors' commission, GOSI, end of service.

Commission is earned on what patients paid on the doctor's invoices in the month (without VAT,
less refunds), at the doctor's rate per line (service, then department, then the doctor's general
rate). The materials or lab cost of a line is the bill line's own cost when entered, otherwise the
service's cost price times the quantity, and counts in proportion to what was paid of the line.
Per doctor, materials are:

- clinic: paid by the clinic:          commission = rate x collected
- shared: taken off the total first:   commission = rate x (collected - materials)
- doctor: paid by the doctor:          commission = rate x collected - materials

A negative month is not taken from the salary: it carries to the next month's commission.
"""

import calendar
import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    CreditNote,
    Doctor,
    DoctorCommissionRule,
    DraftLine,
    Employee,
    Invoice,
    InvoiceLine,
    Patient,
    PayrollLine,
    PayrollRun,
    Receipt,
    ReceiptAllocation,
    Service,
    Setting,
)
from app.services import accounting as acc
from app.services.accounting import RIYADH, Line, err

ZERO = Decimal(0)
CENT = Decimal("0.01")


def money(v: Decimal) -> Decimal:
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- settings
class PayrollSettings(BaseModel):
    """GOSI rates in percent of the GOSI wage. Confirm them on GOSI's site: they change each July."""

    gosi_old_employee: Decimal = Field(Decimal("9.75"), ge=0, le=50)
    gosi_old_employer: Decimal = Field(Decimal("11.75"), ge=0, le=50)
    gosi_new_employee: Decimal = Field(Decimal("10.75"), ge=0, le=50)
    gosi_new_employer: Decimal = Field(Decimal("12.75"), ge=0, le=50)
    gosi_non_saudi_employer: Decimal = Field(Decimal(2), ge=0, le=50)
    gosi_wage_cap: Decimal = Field(Decimal(45000), ge=0)


SETTINGS_KEY = "payroll"


def get_settings(db: Session) -> PayrollSettings:
    row = db.get(Setting, SETTINGS_KEY)
    return PayrollSettings(**(row.value_json if row else {}))


# ---------------------------------------------------------------- commission
@dataclass
class CommissionRow:
    when: datetime
    invoice_id: int
    invoice_no: str
    patient: str
    draft_line_id: int | None
    description: str
    collected: Decimal  # without VAT; negative for a refund
    rate: Decimal
    materials: Decimal
    material_cost: Decimal  # the bill line's whole materials cost
    material_overridden: bool


def _rate(rules: list[DoctorCommissionRule], service_id: int | None, dept: int | None) -> Decimal:
    for r in rules:
        if service_id and r.service_id == service_id:
            return r.percent
    for r in rules:
        if dept and r.department_id == dept and r.service_id is None:
            return r.percent
    for r in rules:
        if r.service_id is None and r.department_id is None:
            return r.percent
    return ZERO


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def commission_rows(db: Session, doctor_id: int, start: date, end: date) -> list[CommissionRow]:
    """Money collected (and refunded) on the doctor's invoices between the dates, per line."""
    t0 = datetime.combine(start, time(0), RIYADH)
    t1 = datetime.combine(end + timedelta(days=1), time(0), RIYADH)
    rules = list(
        db.scalars(select(DoctorCommissionRule).where(DoctorCommissionRule.doctor_id == doctor_id))
    )
    svc = {s.id: s for s in db.scalars(select(Service))}
    events: list[tuple[datetime, Invoice, Decimal]] = []
    for inv, amount, at in db.execute(
        select(Invoice, func.sum(ReceiptAllocation.amount), func.min(Receipt.received_at))
        .join(ReceiptAllocation, ReceiptAllocation.invoice_id == Invoice.id)
        .join(Receipt, Receipt.id == ReceiptAllocation.receipt_id)
        .where(Invoice.doctor_id == doctor_id, Receipt.received_at >= t0, Receipt.received_at < t1)
        .group_by(Invoice.id)
    ):
        vat = money(amount * inv.patient_vat / inv.patient_share) if inv.patient_share else ZERO
        events.append((at, inv, amount - vat))
    for inv, cn in db.execute(
        select(Invoice, CreditNote)
        .join(CreditNote, CreditNote.invoice_id == Invoice.id)
        .where(
            Invoice.doctor_id == doctor_id,
            CreditNote.refunded > 0,
            CreditNote.issued_at >= t0,
            CreditNote.issued_at < t1,
        )
    ):
        vat = money(cn.refunded * cn.patient_vat / cn.patient_share) if cn.patient_share else ZERO
        events.append((cn.issued_at, inv, -(cn.refunded - vat)))
    if not events:
        return []
    inv_ids = {e[1].id for e in events}
    lines: dict[int, list[InvoiceLine]] = defaultdict(list)
    for ln in db.scalars(
        select(InvoiceLine).where(InvoiceLine.invoice_id.in_(inv_ids)).order_by(InvoiceLine.seq)
    ):
        lines[ln.invoice_id].append(ln)
    bills = {e[1].payment_order_id for e in events}
    drafts = {
        (d.parent_id, d.seq): d
        for d in db.scalars(
            select(DraftLine).where(
                DraftLine.parent_type == "payment_order", DraftLine.parent_id.in_(bills)
            )
        )
    }
    names = dict(
        db.execute(
            select(Patient.id, Patient.name_ar).where(
                Patient.id.in_({e[1].patient_id for e in events})
            )
        ).all()
    )
    out = []
    for at, inv, amount in sorted(events, key=lambda e: (e[0], e[1].id)):
        ls = lines[inv.id]
        weights = [ln.patient_share - (ln.vat_amount - ln.insurance_vat) for ln in ls]
        total_w = sum(weights, ZERO)
        for ln, w in zip(ls, weights, strict=True):
            part = money(amount * w / total_w) if total_w else ZERO
            if not part:
                continue
            s = svc.get(ln.service_id) if ln.service_id else None
            d = drafts.get((inv.payment_order_id, ln.seq))
            cost = (
                d.material_cost
                if d is not None and d.material_cost is not None
                else money((s.cost_price if s else ZERO) * ln.qty)
            )
            # The bill line's patient part without VAT: materials count as it is paid.
            base = (d.patient_share - (d.vat_amount - d.insurance_vat)) if d is not None else w
            mat = money(cost * part / base) if base > 0 else ZERO
            out.append(
                CommissionRow(
                    when=at,
                    invoice_id=inv.id,
                    invoice_no=inv.invoice_no,
                    patient=names.get(inv.patient_id, ""),
                    draft_line_id=d.id if d is not None else None,
                    description=ln.description_ar,
                    collected=part,
                    rate=_rate(rules, ln.service_id, s.department_id if s else None),
                    materials=mat,
                    material_cost=cost,
                    material_overridden=d is not None and d.material_cost is not None,
                )
            )
    return out


def commission_of(rows: list[CommissionRow], mode: str) -> tuple[Decimal, Decimal, Decimal]:
    """(collected, materials, commission before any carry) for the doctor's materials option."""
    collected = sum((r.collected for r in rows), ZERO)
    materials = sum((r.materials for r in rows), ZERO)
    if mode == "shared":
        c = sum((r.rate * (r.collected - r.materials) / 100 for r in rows), ZERO)
    else:
        c = sum((r.rate * r.collected / 100 for r in rows), ZERO)
        if mode == "doctor":
            c -= materials
    return collected, materials, money(c)


# ---------------------------------------------------------------- end of service
def eosb_liability(e: Employee, at: date) -> Decimal:
    """End-of-service award if the clinic ended the contract on `at` (Labor Law art. 84): half a
    month's wage per year for the first five years, a full month for each year after; parts of a
    year count. The wage is the last total salary."""
    if at < e.join_date:
        return ZERO
    years = Decimal((at - e.join_date).days + 1) / Decimal(365)
    first = min(years, Decimal(5))
    rest = max(ZERO, years - 5)
    return money(e.monthly_salary * (first / 2 + rest))


# ---------------------------------------------------------------- runs
def _employed(e: Employee, start: date, end: date) -> int:
    """Days of the month the employee worked for the clinic."""
    a = max(start, e.join_date)
    b = min(end, e.end_date) if e.end_date else end
    return max(0, (b - a).days + 1)


def build(db: Session, run: PayrollRun) -> None:
    """(Re)calculate a draft run. Adjustments typed on its lines are kept."""
    if run.status != "draft":
        raise err("payroll_not_draft")
    start, end = month_range(run.year, run.month)
    kept = {
        x.employee_id: (x.adjustment, x.adjustment_note)
        for x in db.scalars(select(PayrollLine).where(PayrollLine.run_id == run.id))
    }
    db.execute(delete(PayrollLine).where(PayrollLine.run_id == run.id))
    s = get_settings(db)
    days_in_month = (end - start).days + 1
    for e in db.scalars(select(Employee).where(Employee.is_active).order_by(Employee.id)):
        days = _employed(e, start, end)
        if days == 0:
            continue
        salary = money(e.monthly_salary * days / days_in_month)
        collected = materials = calc = carry_in = ZERO
        if e.doctor_id:
            rows = commission_rows(db, e.doctor_id, start, end)
            collected, materials, calc = commission_of(rows, e.commission_materials)
            carry_in = _carry_before(db, e.id, run)
        total = calc + carry_in
        commission, carry_out = max(ZERO, total), min(ZERO, total)
        # GOSI counts the same days as the salary: someone who joins on the 30th
        # pays two days' contributions, not a whole month's.
        base = money(min(e.gosi_wage, s.gosi_wage_cap) * days / days_in_month)
        ee = er = ZERO
        if e.gosi_scheme != "none":
            if e.saudi:
                rate_e = s.gosi_old_employee if e.gosi_scheme == "old" else s.gosi_new_employee
                rate_r = s.gosi_old_employer if e.gosi_scheme == "old" else s.gosi_new_employer
                ee, er = money(base * rate_e / 100), money(base * rate_r / 100)
            else:
                er = money(base * s.gosi_non_saudi_employer / 100)
        accrued = db.scalar(
            select(func.coalesce(func.sum(PayrollLine.eosb_accrual), 0))
            .join(PayrollRun, PayrollRun.id == PayrollLine.run_id)
            .where(PayrollLine.employee_id == e.id, PayrollRun.status != "draft")
        )
        eosb = eosb_liability(e, min(end, e.end_date or end)) - accrued
        adj, note = kept.get(e.id, (ZERO, ""))
        db.add(
            PayrollLine(
                run_id=run.id,
                employee_id=e.id,
                salary=salary,
                collected=collected,
                materials=materials,
                commission_calc=calc,
                carry_in=carry_in,
                commission=commission,
                carry_out=carry_out,
                adjustment=adj,
                adjustment_note=note,
                gosi_employee=ee,
                gosi_employer=er,
                eosb_accrual=eosb,
                net_pay=salary + commission + adj - ee,
            )
        )
    db.flush()


def _carry_before(db: Session, employee_id: int, run: PayrollRun) -> Decimal:
    """The negative commission left from the employee's last approved month before this one."""
    prev = db.execute(
        select(PayrollLine.carry_out)
        .join(PayrollRun, PayrollRun.id == PayrollLine.run_id)
        .where(
            PayrollLine.employee_id == employee_id,
            PayrollRun.status != "draft",
            (PayrollRun.year * 12 + PayrollRun.month) < (run.year * 12 + run.month),
        )
        .order_by(PayrollRun.year.desc(), PayrollRun.month.desc())
        .limit(1)
    ).scalar()
    return prev or ZERO


def _side(account_id: int, amount: Decimal, memo: str, debit: bool) -> Line:
    """A line on its usual side, or on the other side when the amount is negative."""
    if (amount >= 0) == debit:
        return Line(account_id, debit=abs(amount), memo=memo)
    return Line(account_id, credit=abs(amount), memo=memo)


def approve(db: Session, run: PayrollRun, user_id: int) -> None:
    if run.status != "draft":
        raise err("payroll_not_draft")
    lines = list(db.scalars(select(PayrollLine).where(PayrollLine.run_id == run.id)))
    if not lines:
        raise err("payroll_empty")
    if any(x.net_pay < 0 for x in lines):
        raise err("negative_net_pay")
    _, end = month_range(run.year, run.month)
    acc.check_open(db, end)
    k = acc.Accounts(db)
    tot = {
        f: sum((getattr(x, f) for x in lines), ZERO)
        for f in (
            "salary",
            "adjustment",
            "commission",
            "gosi_employee",
            "gosi_employer",
            "eosb_accrual",
            "net_pay",
        )
    }
    label = f"{run.month:02d}/{run.year}"
    entry = acc.post(
        db,
        end,
        f"رواتب شهر {label}",
        "payroll",
        [
            _side(k["salaries_exp"], tot["salary"] + tot["adjustment"], "الرواتب", True),
            _side(k["commission_exp"], tot["commission"], "عمولات الأطباء", True),
            _side(k["gosi_exp"], tot["gosi_employer"], "حصة المنشأة", True),
            _side(k["eosb_exp"], tot["eosb_accrual"], "", True),
            _side(k["gosi_payable"], tot["gosi_employee"] + tot["gosi_employer"], "", False),
            _side(k["eosb_provision"], tot["eosb_accrual"], "", False),
            _side(k["salaries_payable"], tot["net_pay"], "", False),
        ],
        user_id,
        # Linked by run.entry_id: a month can be reopened and approved again.
    )
    run.status, run.entry_id = "approved", entry.id
    run.approved_at, run.approved_by = db.scalar(select(func.now())), user_id


def reopen(db: Session, run: PayrollRun, reason: str, user_id: int) -> None:
    """Back to draft (before it is paid): the month's entry is reversed."""
    if run.status != "approved":
        raise err("payroll_not_approved")
    later = db.scalar(
        select(PayrollRun.id).where(
            PayrollRun.status != "draft",
            (PayrollRun.year * 12 + PayrollRun.month) > (run.year * 12 + run.month),
        )
    )
    if later:
        raise err("later_month_approved")  # its carried commission depends on this month
    from app.models import JournalEntry

    acc.reverse(
        db,
        db.get(JournalEntry, run.entry_id),
        db.scalar(select(func.current_date())),
        reason,
        user_id,
    )
    run.status, run.entry_id, run.approved_at, run.approved_by = "draft", None, None, None


def pay(db: Session, run: PayrollRun, paid_on: date, user_id: int) -> None:
    """The salaries left the bank (one transfer for the month)."""
    if run.status != "approved":
        raise err("payroll_not_approved")
    acc.check_open(db, paid_on)
    k = acc.Accounts(db)
    net = (
        db.scalar(select(func.sum(PayrollLine.net_pay)).where(PayrollLine.run_id == run.id)) or ZERO
    )
    entry = acc.post(
        db,
        paid_on,
        f"صرف رواتب شهر {run.month:02d}/{run.year}",
        "payroll",
        [Line(k["salaries_payable"], debit=net), Line(k["bank"], credit=net)],
        user_id,
    )
    run.status, run.paid_entry_id, run.paid_on = "paid", entry.id, paid_on


def mudad_csv(db: Session, run: PayrollRun) -> bytes:
    """The month's salaries for the wage protection file (Mudad). The total salary is split as
    basic = the GOSI wage, housing 0, other = the rest plus commission and additions; deductions
    are the employee's GOSI and any negative adjustment. Check the columns against Mudad's
    current template before uploading."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "Employee Name",
            "Employee ID",
            "Nationality",
            "Bank",
            "IBAN",
            "Basic Salary",
            "Housing Allowance",
            "Other Earnings",
            "Deductions",
            "Net Salary",
        ]
    )
    for x, e in db.execute(
        select(PayrollLine, Employee)
        .join(Employee, Employee.id == PayrollLine.employee_id)
        .where(PayrollLine.run_id == run.id)
        .order_by(Employee.name_ar)
    ):
        basic = min(e.gosi_wage, x.salary)
        other = x.salary - basic + x.commission + max(ZERO, x.adjustment)
        deductions = x.gosi_employee - min(ZERO, x.adjustment)
        w.writerow(
            [
                e.name_en or e.name_ar,
                e.national_id,
                e.nationality,
                e.bank_name,
                e.iban,
                f"{basic:.2f}",
                "0.00",
                f"{other:.2f}",
                f"{deductions:.2f}",
                f"{x.net_pay:.2f}",
            ]
        )
    return ("﻿" + buf.getvalue()).encode("utf-8")


def doctor_name(db: Session, doctor_id: int | None) -> str | None:
    return db.scalar(select(Doctor.name_ar).where(Doctor.id == doctor_id)) if doctor_id else None
