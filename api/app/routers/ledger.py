"""Final invoices, receipts, credit notes, deposits, patient accounts and the cash box (SPEC 10.5–10.9).

There are no update or delete endpoints for issued documents; the database rejects them too.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, PlainSerializer
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.audit import log_event
from app.crud import not_found, updater_name
from app.deps import DbSession, Principal, check_version, require
from app.models import (
    CashClosing,
    CreditNote,
    CreditNoteLine,
    Doctor,
    Invoice,
    InvoiceLine,
    Patient,
    PaymentOrder,
    Quotation,
    Receipt,
    ReceiptAllocation,
    ReceiptPayment,
    TreatmentPlan,
    User,
)
from app.services import documents, ledger
from app.services.ledger import CreditLineIn, PaymentIn, RefundIn, err
from app.services.scheduling import local

Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]

from app.scope import check_doctor, check_patient, scoped_doctor

router = APIRouter(tags=["ledger"])
IView = Depends(require("invoice.view"))
Collect = Depends(require("payment.collect"))
Credit = Depends(require("invoice.credit_note"))


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name_ar).where(User.id.in_(ids))).all())


def _patient(db: Session, pid: int, p: Principal | None = None) -> Patient:
    if p is not None:
        check_patient(db, p, pid)  # a doctor works with their own patients only
    pt = db.get(Patient, pid)
    if pt is None or pt.deleted_at is not None:
        raise not_found()
    return pt


# ---------------------------------------------------------------- shapes
class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    seq: int
    service_id: int | None
    description_ar: str
    description_en: str
    price: Money
    qty: Money
    discount_amount: Money
    discount_pct: Money
    gross: Money
    discount: Money
    net: Money
    vat_rate: Money
    vat_amount: Money
    line_total: Money
    patient_share: Money
    insurance_share: Money
    teeth: list[int]
    credited_qty: Money = Decimal(0)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    invoice_no: str
    uuid: UUID
    payment_order_id: int
    patient_id: int
    doctor_id: int | None
    clinic_id: int | None
    plan_id: int | None
    installment_id: int | None
    issued_at: datetime
    issued_by: int
    notes: str
    insurance: dict | None
    buyer_name_ar: str
    buyer_name_en: str
    buyer_national_id: str
    buyer_nationality: str
    buyer_file_no: int
    saudi: bool
    seller_name_ar: str
    seller_name_en: str
    seller_vat_no: str
    seller_cr_no: str
    seller_address_ar: str
    gross: Money
    discount: Money
    net: Money
    vat: Money
    total: Money
    insurance_share: Money
    patient_share: Money
    previous_hash: str
    hash: str
    qr_payload: str
    portion: Decimal = Decimal(1)
    corrects_invoice_id: int | None = None
    corrects_invoice_no: str | None = None
    corrected_by: list[dict] = []  # invoices that correct this one: id, invoice_no
    outstanding: Money = Decimal(0)
    credited: Money = Decimal(0)
    issued_by_name: str | None = None
    doctor_name_ar: str | None = None
    order_no: str | None = None
    quotation_no: str | None = None  # the quotation the bill came from (shown instead of the order)
    lines: list[InvoiceLineOut] = []
    credit_notes: list["CreditNoteBrief"] = []
    receipts: list["ReceiptBrief"] = []


class CreditNoteBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    credit_note_no: str
    issued_at: datetime
    reason: str
    total: Money
    patient_share: Money
    refunded: Money


class ReceiptBrief(BaseModel):
    id: int
    receipt_no: str
    kind: str
    received_at: datetime
    amount: Money  # the part of this receipt for the invoice in question (or the receipt total)


class CreditNoteLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    invoice_line_id: int
    qty: Money
    net: Money
    vat: Money
    total: Money
    patient_share: Money
    insurance_share: Money
    description_ar: str = ""
    description_en: str = ""
    price: Money = Decimal(0)
    vat_rate: Money = Decimal(0)


class CreditNoteOut(CreditNoteBrief):
    uuid: UUID
    invoice_id: int
    invoice_no: str = ""
    invoice_issued_at: datetime | None = None
    patient_id: int
    issued_by: int
    issued_by_name: str | None = None
    net: Money
    vat: Money
    insurance_share: Money
    balance_reduced: Money
    previous_hash: str
    hash: str
    qr_payload: str
    buyer_name_ar: str = ""
    buyer_name_en: str = ""
    buyer_file_no: int = 0
    seller_name_ar: str = ""
    seller_name_en: str = ""
    seller_vat_no: str = ""
    lines: list[CreditNoteLineOut] = []
    refund_receipt_id: int | None = None


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    method: str
    amount: Money
    reference: str


class AllocationOut(BaseModel):
    invoice_id: int
    invoice_no: str
    amount: Money


class ReceiptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    receipt_no: str
    kind: str
    patient_id: int
    invoice_id: int | None
    credit_note_id: int | None
    plan_id: int | None
    received_by: int
    received_at: datetime
    total: Money
    vat: Money
    note: str
    received_by_name: str | None = None
    patient_name_ar: str = ""
    patient_name_en: str = ""
    patient_file_no: int = 0
    credit_note_no: str | None = None
    payments: list[PaymentOut] = []
    allocations: list[AllocationOut] = []
    balance_after: Money | None = None
    deposit_after: Money | None = None


InvoiceOut.model_rebuild()


def _invoice_out(db: Session, inv: Invoice, full: bool = True) -> InvoiceOut:
    o = InvoiceOut.model_validate(inv)
    o.outstanding = ledger.outstanding(db, [inv.id])[inv.id]
    o.issued_by_name = _names(db, {inv.issued_by}).get(inv.issued_by)
    o.order_no = db.scalar(
        select(PaymentOrder.order_no).where(PaymentOrder.id == inv.payment_order_id)
    )
    o.quotation_no = db.scalar(
        select(Quotation.quotation_no)
        .join(PaymentOrder, PaymentOrder.quotation_id == Quotation.id)
        .where(PaymentOrder.id == inv.payment_order_id)
    )
    if inv.doctor_id:
        o.doctor_name_ar = db.scalar(select(Doctor.name_ar).where(Doctor.id == inv.doctor_id))
    if inv.corrects_invoice_id:
        o.corrects_invoice_no = db.scalar(
            select(Invoice.invoice_no).where(Invoice.id == inv.corrects_invoice_id)
        )
    o.corrected_by = [
        {"id": i, "invoice_no": n}
        for i, n in db.execute(
            select(Invoice.id, Invoice.invoice_no)
            .where(
                # Correcting one part payment corrects the whole bill (owner, 2026-12-02).
                Invoice.corrects_invoice_id.in_(
                    select(Invoice.id).where(Invoice.payment_order_id == inv.payment_order_id)
                )
            )
            .order_by(Invoice.id)
        )
    ]
    cns = list(
        db.scalars(
            select(CreditNote).where(CreditNote.invoice_id == inv.id).order_by(CreditNote.id)
        )
    )
    o.credited = sum((c.total for c in cns), Decimal(0))
    if not full:
        return o
    done = ledger.credited_by_line(db, inv.id)
    o.lines = []
    for ln in db.scalars(
        select(InvoiceLine).where(InvoiceLine.invoice_id == inv.id).order_by(InvoiceLine.seq)
    ):
        lo = InvoiceLineOut.model_validate(ln)
        lo.credited_qty = done.get(ln.id, {}).get("qty", Decimal(0))
        o.lines.append(lo)
    o.credit_notes = [CreditNoteBrief.model_validate(c) for c in cns]
    rows = db.execute(
        select(
            Receipt.id,
            Receipt.receipt_no,
            Receipt.kind,
            Receipt.received_at,
            ReceiptAllocation.amount,
        )
        .join(ReceiptAllocation, ReceiptAllocation.receipt_id == Receipt.id)
        .where(ReceiptAllocation.invoice_id == inv.id)
    ).all()
    refunds = db.execute(
        select(
            Receipt.id, Receipt.receipt_no, Receipt.kind, Receipt.received_at, Receipt.total
        ).where(Receipt.invoice_id == inv.id, Receipt.kind == "refund")
    ).all()
    o.receipts = sorted(
        [
            ReceiptBrief(id=r[0], receipt_no=r[1], kind=r[2], received_at=r[3], amount=r[4])
            for r in [*rows, *refunds]
        ],
        key=lambda r: r.received_at,
    )
    return o


def _receipt_out(db: Session, r: Receipt) -> ReceiptOut:
    o = ReceiptOut.model_validate(r)
    o.received_by_name = _names(db, {r.received_by}).get(r.received_by)
    pt = db.get(Patient, r.patient_id)
    o.patient_name_ar, o.patient_name_en, o.patient_file_no = (
        pt.name_ar,
        pt.name_en or "",
        pt.file_no,
    )
    o.payments = [
        PaymentOut.model_validate(x)
        for x in db.scalars(
            select(ReceiptPayment)
            .where(ReceiptPayment.receipt_id == r.id)
            .order_by(ReceiptPayment.id)
        )
    ]
    o.allocations = [
        AllocationOut(invoice_id=i, invoice_no=n, amount=a)
        for i, n, a in db.execute(
            select(ReceiptAllocation.invoice_id, Invoice.invoice_no, ReceiptAllocation.amount)
            .join(Invoice, Invoice.id == ReceiptAllocation.invoice_id)
            .where(ReceiptAllocation.receipt_id == r.id)
            .order_by(ReceiptAllocation.id)
        ).all()
    ]
    if r.credit_note_id:
        o.credit_note_no = db.scalar(
            select(CreditNote.credit_note_no).where(CreditNote.id == r.credit_note_id)
        )
    return o


def _receipt_list_out(db: Session, rows: list[Receipt]) -> list[ReceiptOut]:
    """_receipt_out for many receipts in a few queries (it was five queries per receipt)."""
    if not rows:
        return []
    ids = [r.id for r in rows]
    names = _names(db, {r.received_by for r in rows})
    patients = {
        pt.id: pt
        for pt in db.scalars(select(Patient).where(Patient.id.in_({r.patient_id for r in rows})))
    }
    pays: dict[int, list[PaymentOut]] = {}
    for x in db.scalars(
        select(ReceiptPayment).where(ReceiptPayment.receipt_id.in_(ids)).order_by(ReceiptPayment.id)
    ):
        pays.setdefault(x.receipt_id, []).append(PaymentOut.model_validate(x))
    allocs: dict[int, list[AllocationOut]] = {}
    for rid, i, n, a in db.execute(
        select(
            ReceiptAllocation.receipt_id,
            ReceiptAllocation.invoice_id,
            Invoice.invoice_no,
            ReceiptAllocation.amount,
        )
        .join(Invoice, Invoice.id == ReceiptAllocation.invoice_id)
        .where(ReceiptAllocation.receipt_id.in_(ids))
        .order_by(ReceiptAllocation.id)
    ):
        allocs.setdefault(rid, []).append(AllocationOut(invoice_id=i, invoice_no=n, amount=a))
    cn_nos = dict(
        db.execute(
            select(CreditNote.id, CreditNote.credit_note_no).where(
                CreditNote.id.in_({r.credit_note_id for r in rows if r.credit_note_id})
            )
        ).all()
    )
    out = []
    for r in rows:
        o = ReceiptOut.model_validate(r)
        o.received_by_name = names.get(r.received_by)
        pt = patients[r.patient_id]
        o.patient_name_ar, o.patient_name_en, o.patient_file_no = (
            pt.name_ar,
            pt.name_en or "",
            pt.file_no,
        )
        o.payments = pays.get(r.id, [])
        o.allocations = allocs.get(r.id, [])
        if r.credit_note_id:
            o.credit_note_no = cn_nos.get(r.credit_note_id)
        out.append(o)
    return out


def _credit_out(db: Session, cn: CreditNote) -> CreditNoteOut:
    o = CreditNoteOut.model_validate(cn)
    inv = db.get(Invoice, cn.invoice_id)
    o.invoice_no, o.invoice_issued_at = inv.invoice_no, inv.issued_at
    o.buyer_name_ar, o.buyer_name_en, o.buyer_file_no = (
        inv.buyer_name_ar,
        inv.buyer_name_en,
        inv.buyer_file_no,
    )
    o.seller_name_ar, o.seller_name_en, o.seller_vat_no = (
        inv.seller_name_ar,
        inv.seller_name_en,
        inv.seller_vat_no,
    )
    o.issued_by_name = _names(db, {cn.issued_by}).get(cn.issued_by)
    o.lines = []
    for c, ln in db.execute(
        select(CreditNoteLine, InvoiceLine)
        .join(InvoiceLine, InvoiceLine.id == CreditNoteLine.invoice_line_id)
        .where(CreditNoteLine.credit_note_id == cn.id)
        .order_by(InvoiceLine.seq)
    ).all():
        lo = CreditNoteLineOut.model_validate(c)
        lo.description_ar, lo.description_en = ln.description_ar, ln.description_en
        lo.price, lo.vat_rate = ln.price, ln.vat_rate
        o.lines.append(lo)
    o.refund_receipt_id = db.scalar(select(Receipt.id).where(Receipt.credit_note_id == cn.id))
    return o


def _with_balances(db: Session, o: ReceiptOut, patient_id: int) -> ReceiptOut:
    bal, dep = db.execute(
        select(Patient.balance, Patient.deposit_balance).where(Patient.id == patient_id)
    ).one()
    o.balance_after, o.deposit_after = bal, dep
    return o


# ---------------------------------------------------------------- collect a payment order
class CollectIn(BaseModel):
    request_key: UUID | None = None  # one per payment form: a resend is not paid twice
    version: int
    expected_patient_share: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    payments: list[PaymentIn] = Field([], max_length=10)
    note: str = Field("", max_length=1000)


class CollectOut(BaseModel):
    # None when nothing was paid now: the whole bill is then owed (no invoice yet).
    invoice: InvoiceOut | None
    receipt: ReceiptOut | None
    remaining: Money = Decimal(0)


@router.post("/payment-orders/{pid}/collect", response_model=CollectOut, status_code=201)
def collect_payment(pid: int, body: CollectIn, db: DbSession, p: Principal = Collect) -> CollectOut:
    """Paying a payment order issues the final invoice and the receipt together (SPEC 10.5)."""
    po = db.get(PaymentOrder, pid, with_for_update=True)
    if po is None or po.deleted_at is not None:
        raise not_found()
    if body.request_key and (
        done := db.scalar(select(Receipt).where(Receipt.request_key == body.request_key))
    ):
        # Sent again after the network dropped: the bill was already paid, show that payment.
        inv = db.get(Invoice, done.invoice_id) if done.invoice_id else None
        return CollectOut(
            invoice=_invoice_out(db, inv) if inv else None,
            receipt=_with_balances(db, _receipt_out(db, done), po.patient_id),
            remaining=ledger.order_remaining(po),
        )
    check_version(po.version, body.version, updater_name(db, po), po.updated_at)
    if po.status not in ("sent", "part_paid"):
        raise err("document_closed", status.HTTP_409_CONFLICT, status=po.status)
    patient = db.get(Patient, po.patient_id)
    today = local(db.scalar(select(func.now()))).date()
    # Amounts are fixed once part of the bill is paid; before that they may still change.
    changed = po.status == "sent" and documents.recalculate(db, po, "payment_order", patient, today)
    if changed or body.expected_patient_share != po.patient_share:
        # Amounts changed since it was written (daily insurance limit used, VAT rate, nationality):
        # save the new amounts and let reception confirm them before taking money.
        po.updated_by = p.user.id
        db.commit()
        raise err(
            "totals_changed",
            status.HTTP_409_CONFLICT,
            patient_share=f"{po.patient_share:.2f}",
            total=f"{po.total:.2f}",
        )
    db.info["receipt_request_key"] = body.request_key
    try:
        res = ledger.collect(db, po, body.payments, body.note, p)
    finally:
        db.info.pop("receipt_request_key", None)
    db.commit()
    receipt = (
        _with_balances(db, _receipt_out(db, res.receipt), po.patient_id) if res.receipt else None
    )
    return CollectOut(
        invoice=_invoice_out(db, res.invoice) if res.invoice else None,
        receipt=receipt,
        remaining=ledger.order_remaining(po),
    )


class CloseIn(BaseModel):
    version: int
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/payment-orders/{pid}/close", status_code=200)
def close_payment_order(
    pid: int, body: CloseIn, db: DbSession, p: Principal = Depends(require("invoice.credit_note"))
) -> dict:
    """Write off what is left on a part-paid bill (the patient will not pay it), with a reason."""
    po = db.get(PaymentOrder, pid, with_for_update=True)
    if po is None or po.deleted_at is not None:
        raise not_found()
    check_version(po.version, body.version, updater_name(db, po), po.updated_at)
    left = ledger.close_order(db, po, body.reason, p)
    log_event(db, "close_bill", "payment_orders", po.id, new={"written_off": f"{left:.2f}"})
    db.commit()
    return {"id": po.id, "status": po.status, "written_off": f"{left:.2f}"}


# ---------------------------------------------------------------- invoices
def _invoice_list_out(db: Session, rows: list[Invoice]) -> list[InvoiceOut]:
    """The list view of _invoice_out(full=False) for many invoices in a few queries (it used to
    take about eight queries per invoice: 1.3 s for the 200 newest)."""
    if not rows:
        return []
    ids = [i.id for i in rows]
    po_ids = {i.payment_order_id for i in rows if i.payment_order_id}
    owed = ledger.outstanding(db, ids)
    names = _names(db, {i.issued_by for i in rows})
    orders = dict(
        db.execute(
            select(PaymentOrder.id, PaymentOrder.order_no).where(PaymentOrder.id.in_(po_ids))
        ).all()
    )
    quotes = dict(
        db.execute(
            select(PaymentOrder.id, Quotation.quotation_no)
            .join(Quotation, PaymentOrder.quotation_id == Quotation.id)
            .where(PaymentOrder.id.in_(po_ids))
        ).all()
    )
    doctors = dict(
        db.execute(
            select(Doctor.id, Doctor.name_ar).where(
                Doctor.id.in_({i.doctor_id for i in rows if i.doctor_id})
            )
        ).all()
    )
    corrects = dict(
        db.execute(
            select(Invoice.id, Invoice.invoice_no).where(
                Invoice.id.in_({i.corrects_invoice_id for i in rows if i.corrects_invoice_id})
            )
        ).all()
    )
    # Correcting one part payment corrects the whole bill (owner, 2026-12-02): by bill.
    fixed_by: dict[int, list[dict]] = {}
    original = aliased(Invoice)
    for po, i, n in db.execute(
        select(original.payment_order_id, Invoice.id, Invoice.invoice_no)
        .join(original, Invoice.corrects_invoice_id == original.id)
        .where(original.payment_order_id.in_(po_ids))
        .order_by(Invoice.id)
    ):
        fixed_by.setdefault(po, []).append({"id": i, "invoice_no": n})
    credited = dict(
        db.execute(
            select(CreditNote.invoice_id, func.sum(CreditNote.total))
            .where(CreditNote.invoice_id.in_(ids))
            .group_by(CreditNote.invoice_id)
        ).all()
    )
    out = []
    for inv in rows:
        o = InvoiceOut.model_validate(inv)
        o.outstanding = owed[inv.id]
        o.issued_by_name = names.get(inv.issued_by)
        o.order_no = orders.get(inv.payment_order_id)
        o.quotation_no = quotes.get(inv.payment_order_id)
        if inv.doctor_id:
            o.doctor_name_ar = doctors.get(inv.doctor_id)
        if inv.corrects_invoice_id:
            o.corrects_invoice_no = corrects.get(inv.corrects_invoice_id)
        o.corrected_by = list(fixed_by.get(inv.payment_order_id, []))
        o.credited = credited.get(inv.id, Decimal(0))
        out.append(o)
    return out


@router.get("/invoices", response_model=list[InvoiceOut])
def list_invoices(
    db: DbSession,
    p: Principal = IView,
    patient_id: int | None = None,
    q: str | None = Query(None, max_length=40),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    unpaid: bool = False,
    limit: int = Query(200, ge=1, le=1000),
) -> list[InvoiceOut]:
    stmt = select(Invoice)
    if (mine := scoped_doctor(db, p)) is not None:
        stmt = stmt.where(Invoice.doctor_id == mine)
    if patient_id:
        stmt = stmt.where(Invoice.patient_id == patient_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Invoice.invoice_no.ilike(like),
                Invoice.buyer_name_ar.ilike(like),
                Invoice.buyer_name_en.ilike(like),
            )
        )
    if date_from:
        stmt = stmt.where(Invoice.issued_at >= date_from)
    if date_to:
        stmt = stmt.where(Invoice.issued_at < date_to)
    rows = list(db.scalars(stmt.order_by(Invoice.issued_at.desc(), Invoice.id.desc()).limit(limit)))
    out = _invoice_list_out(db, rows)
    return [o for o in out if o.outstanding > 0] if unpaid else out


@router.get("/invoices/{iid}", response_model=InvoiceOut)
def get_invoice(iid: int, db: DbSession, p: Principal = IView) -> InvoiceOut:
    inv = db.get(Invoice, iid)
    if inv is None:
        raise not_found()
    check_doctor(db, p, inv.doctor_id, hide=True)
    return _invoice_out(db, inv)


class CreditIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
    lines: list[CreditLineIn] | None = Field(None, max_length=100)  # None = the whole invoice
    refund: RefundIn | None = None
    request_key: UUID | None = None  # one per form: a resend gives no second refund


@router.post("/invoices/{iid}/credit-notes", response_model=CreditNoteOut, status_code=201)
def create_credit_note(
    iid: int, body: CreditIn, db: DbSession, p: Principal = Credit
) -> CreditNoteOut:
    inv = db.get(Invoice, iid)
    if inv is None:
        raise not_found()
    if body.lines is not None and not body.lines:
        raise err("nothing_to_credit")
    if body.request_key and (
        done := db.scalar(select(CreditNote).where(CreditNote.request_key == body.request_key))
    ):
        if done.invoice_id != iid:
            raise err("duplicate", status.HTTP_409_CONFLICT)
        return _credit_out(db, done)
    db.info["credit_request_key"] = body.request_key
    try:
        cn = ledger.issue_credit_note(db, inv, body.reason, body.lines, body.refund, p)
    finally:
        db.info.pop("credit_request_key", None)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        done = db.scalar(select(CreditNote).where(CreditNote.request_key == body.request_key))
        if done is None or body.request_key is None:
            raise
        return _credit_out(db, done)
    return _credit_out(db, cn)


class CorrectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
    lines: list[documents.LineIn] = Field(min_length=1, max_length=100)
    doctor_id: int | None = None  # the original invoice's doctor when left out
    notes: str | None = Field(None, max_length=4000)


class CorrectOut(BaseModel):
    credit_note: CreditNoteOut  # the first one (kept for older screens)
    credit_notes: list[CreditNoteOut]  # one per invoice of the bill that still had something left
    invoice: InvoiceOut | None  # the corrected invoice (None if nothing could be paid from credit)
    payment_order_id: int
    remaining: Money  # still owed on the corrected bill (it cost more than was paid)


@router.post("/invoices/{iid}/correct", response_model=CorrectOut, status_code=201)
def correct_invoice(
    iid: int, body: CorrectIn, db: DbSession, p: Principal = Depends(require("invoice.correct"))
) -> CorrectOut:
    """Fix a mistake on an issued invoice (owner, 2026-11-18; accountants too and whole bills,
    2026-12-02). Issued invoices stay as they are (ZATCA): every invoice of the bill is credited,
    what was paid on them goes to the patient's account, the rest still owed on the bill is
    dropped, and a corrected bill is issued and paid from that money. If the corrected bill costs
    more, the rest is owed; if less, the difference stays on the patient's account."""
    from app.routers.billing import _AllowFreeLine, _new_po

    inv = db.get(Invoice, iid, with_for_update=True)
    if inv is None:
        raise not_found()
    old_po = db.get(PaymentOrder, inv.payment_order_id, with_for_update=True)
    bill = list(
        db.scalars(
            select(Invoice)
            .where(Invoice.payment_order_id == inv.payment_order_id)
            .order_by(Invoice.id)
            .with_for_update()
        )
    )
    ids = [b.id for b in bill]
    if db.scalar(
        select(Invoice.id).where(Invoice.corrects_invoice_id.in_(ids)).limit(1)
    ) or db.scalar(
        select(PaymentOrder.id).where(PaymentOrder.corrects_invoice_id.in_(ids)).limit(1)
    ):
        raise err("already_corrected", status.HTTP_409_CONFLICT)
    reason = body.reason.strip()
    notes = []
    for b in bill:
        if not any(
            ln.qty > ledger.credited_by_line(db, b.id).get(ln.id, {}).get("qty", Decimal(0))
            for ln in db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == b.id))
        ):
            continue  # already credited in full
        notes.append(
            ledger.issue_credit_note(
                db, b, f"تصحيح الفاتورة: {reason}", None, ledger.RefundIn(to_deposit=True), p
            )
        )
    if not notes:
        raise err("nothing_to_credit")
    if old_po.status == "part_paid":
        # What was still owed on the wrong bill is not owed any more: the corrected bill replaces it.
        ledger.close_order(db, old_po, f"تصحيح الفاتورة {inv.invoice_no}: {reason}", p)
    snap = inv.insurance or {}
    choice = documents.InsuranceChoice(
        use_insurance=bool(snap),
        class_id=snap.get("class_id"),
        policy_no=snap.get("policy_no"),
        membership_no=snap.get("membership_no"),
    )
    # Whoever may correct invoices sets the corrected prices (no price range check).
    po = _new_po(
        db,
        inv.patient_id,
        body.doctor_id if body.doctor_id is not None else inv.doctor_id,
        inv.plan_id,
        body.notes if body.notes is not None else inv.notes,
        body.lines,
        choice,
        _AllowFreeLine(p),
    )
    at = db.scalar(select(func.now()))
    po.status, po.sent_at, po.sent_by = "sent", at, p.user.id
    po.reception_note = f"تصحيح الفاتورة {inv.invoice_no}: {reason}"
    po.corrects_invoice_id = inv.id
    db.flush()
    amount = min(po.patient_share, sum((c.refunded for c in notes), Decimal(0)))
    pays = [ledger.PaymentIn(method="deposit", amount=amount)] if amount > 0 else []
    res = ledger.collect(db, po, pays, f"تصحيح الفاتورة {inv.invoice_no}", p)
    log_event(
        db,
        "correct_invoice",
        "invoices",
        inv.id,
        new={
            "reason": reason,
            "invoices": [b.invoice_no for b in bill],
            "credit_notes": [c.credit_note_no for c in notes],
            "payment_order": po.order_no,
        },
    )
    db.commit()
    outs = [_credit_out(db, c) for c in notes]
    return CorrectOut(
        credit_note=outs[0],
        credit_notes=outs,
        invoice=_invoice_out(db, res.invoice) if res.invoice else None,
        payment_order_id=po.id,
        remaining=ledger.order_remaining(po),
    )


@router.get("/credit-notes", response_model=list[CreditNoteBrief])
def list_credit_notes(
    db: DbSession,
    _: Principal = IView,
    patient_id: int | None = None,
    limit: int = Query(200, ge=1, le=1000),
) -> list[CreditNoteBrief]:
    stmt = select(CreditNote)
    if patient_id:
        stmt = stmt.where(CreditNote.patient_id == patient_id)
    return [
        CreditNoteBrief.model_validate(c)
        for c in db.scalars(stmt.order_by(CreditNote.id.desc()).limit(limit))
    ]


@router.get("/credit-notes/{cid}", response_model=CreditNoteOut)
def get_credit_note(cid: int, db: DbSession, _: Principal = IView) -> CreditNoteOut:
    cn = db.get(CreditNote, cid)
    if cn is None:
        raise not_found()
    return _credit_out(db, cn)


# ---------------------------------------------------------------- receipts
def _can_see_money(p: Principal) -> None:
    if not (p.can("invoice.view") or p.can("payment.collect")):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail={"code": "forbidden", "missing": ["invoice.view"]}
        )


@router.get("/receipts", response_model=list[ReceiptOut])
def list_receipts(
    db: DbSession,
    p: Principal = Depends(require()),
    patient_id: int | None = None,
    kind: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
) -> list[ReceiptOut]:
    _can_see_money(p)
    stmt = select(Receipt)
    if patient_id:
        stmt = stmt.where(Receipt.patient_id == patient_id)
    if kind:
        stmt = stmt.where(Receipt.kind == kind)
    return _receipt_list_out(db, list(db.scalars(stmt.order_by(Receipt.id.desc()).limit(limit))))


@router.get("/receipts/{rid}", response_model=ReceiptOut)
def get_receipt(rid: int, db: DbSession, p: Principal = Depends(require())) -> ReceiptOut:
    _can_see_money(p)
    r = db.get(Receipt, rid)
    if r is None:
        raise not_found()
    return _receipt_out(db, r)


# ---------------------------------------------------------------- patient account
class UnpaidOrder(BaseModel):
    id: int
    order_no: str
    quotation_no: str | None = None
    sent_at: datetime | None
    doctor_name_ar: str | None
    patient_share: Money
    paid_amount: Money
    remaining: Money
    version: int


class AccountOut(BaseModel):
    patient_id: int
    balance: Money
    deposit_balance: Money
    unpaid: list[InvoiceOut]  # invoices issued in full before 2026-11-18, not fully paid
    unpaid_orders: list[UnpaidOrder] = []
    receipts: list[ReceiptOut]


@router.get("/patients/{pid}/account", response_model=AccountOut)
def patient_account(pid: int, db: DbSession, p: Principal = Depends(require())) -> AccountOut:
    _can_see_money(p)
    pt = _patient(db, pid, p)
    db.refresh(pt)
    ids = list(db.scalars(select(Invoice.id).where(Invoice.patient_id == pid)))
    owed = {i for i, o in ledger.outstanding(db, ids).items() if o > 0}
    unpaid = _invoice_list_out(
        db,
        list(db.scalars(select(Invoice).where(Invoice.id.in_(owed)).order_by(Invoice.issued_at))),
    )
    receipts = _receipt_list_out(
        db,
        list(
            db.scalars(
                select(Receipt)
                .where(Receipt.patient_id == pid)
                .order_by(Receipt.id.desc())
                .limit(30)
            )
        ),
    )
    doctors = dict(db.execute(select(Doctor.id, Doctor.name_ar)).all())
    unpaid_orders = [
        UnpaidOrder(
            id=po.id,
            order_no=po.order_no,
            quotation_no=db.scalar(
                select(Quotation.quotation_no).where(Quotation.id == po.quotation_id)
            )
            if po.quotation_id
            else None,
            sent_at=po.sent_at,
            doctor_name_ar=doctors.get(po.doctor_id),
            patient_share=po.patient_share,
            paid_amount=po.paid_amount,
            remaining=ledger.order_remaining(po),
            version=po.version,
        )
        for po in db.scalars(
            select(PaymentOrder)
            .where(PaymentOrder.patient_id == pid, PaymentOrder.status == "part_paid")
            .order_by(PaymentOrder.sent_at, PaymentOrder.id)
        )
    ]
    return AccountOut(
        patient_id=pid,
        balance=pt.balance,
        deposit_balance=pt.deposit_balance,
        unpaid=unpaid,
        unpaid_orders=unpaid_orders,
        receipts=receipts,
    )


class PayBalanceIn(BaseModel):
    request_key: UUID | None = None  # one per payment form: a resend is not paid twice
    payments: list[PaymentIn] = Field(min_length=1, max_length=10)
    invoice_ids: list[int] | None = None
    order_ids: list[int] | None = None
    note: str = Field("", max_length=1000)


def _once(db: Session, key: UUID | None, pid: int, make) -> Receipt:
    """Take a payment once per form (request_key): a resend returns the first receipt."""
    if key:
        old = db.scalar(select(Receipt).where(Receipt.request_key == key))
        if old is not None:
            if old.patient_id != pid:
                raise err("duplicate", status.HTTP_409_CONFLICT)
            return old
    db.info["receipt_request_key"] = key
    try:
        r = make()
    finally:
        db.info.pop("receipt_request_key", None)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        old = db.scalar(select(Receipt).where(Receipt.request_key == key)) if key else None
        if old is None or old.patient_id != pid:
            raise
        return old
    return r


@router.post("/patients/{pid}/payments", response_model=ReceiptOut, status_code=201)
def pay_balance(pid: int, body: PayBalanceIn, db: DbSession, p: Principal = Collect) -> ReceiptOut:
    pt = _patient(db, pid, p)
    r = _once(
        db,
        body.request_key,
        pid,
        lambda: ledger.pay_balance(
            db, pt, body.payments, body.invoice_ids, body.note, p, body.order_ids
        ),
    )
    return _with_balances(db, _receipt_out(db, r), pid)


class DepositIn(BaseModel):
    request_key: UUID | None = None  # one per payment form: a resend is not paid twice
    payments: list[PaymentIn] = Field(min_length=1, max_length=10)
    plan_id: int | None = None
    note: str = Field("", max_length=1000)


@router.post("/patients/{pid}/deposits", response_model=ReceiptOut, status_code=201)
def take_deposit(pid: int, body: DepositIn, db: DbSession, p: Principal = Collect) -> ReceiptOut:
    pt = _patient(db, pid, p)
    if body.plan_id is not None:
        plan = db.get(TreatmentPlan, body.plan_id)
        if plan is None or plan.patient_id != pid or plan.deleted_at is not None:
            raise err("unknown_plan")
    r = _once(
        db,
        body.request_key,
        pid,
        lambda: ledger.take_deposit(db, pt, body.payments, body.plan_id, body.note, p),
    )
    return _with_balances(db, _receipt_out(db, r), pid)


class DepositRefundIn(BaseModel):
    request_key: UUID | None = None
    payments: list[PaymentIn] = Field(min_length=1, max_length=10)
    note: str = Field(min_length=3, max_length=1000)


@router.post("/patients/{pid}/deposit-refunds", response_model=ReceiptOut, status_code=201)
def refund_deposit(
    pid: int, body: DepositRefundIn, db: DbSession, p: Principal = Credit
) -> ReceiptOut:
    """Give money held on account back to the patient (needs the refund permission)."""
    pt = _patient(db, pid, p)
    r = _once(
        db,
        body.request_key,
        pid,
        lambda: ledger.refund_deposit(db, pt, body.payments, body.note, p),
    )
    return _with_balances(db, _receipt_out(db, r), pid)


# ---------------------------------------------------------------- cash box (SPEC 10.9)
class ClosingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    from_at: datetime | None
    to_at: datetime
    totals_json: dict
    note: str
    closed_by: int
    closed_at: datetime
    user_name: str | None = None
    closed_by_name: str | None = None


class BoxOut(BaseModel):
    user_id: int
    user_name: str | None
    totals: dict
    last_closing: ClosingOut | None


def _box_user(p: Principal, user_id: int | None) -> int:
    """Your own box needs payment.collect; another user's needs cashbox.close."""
    uid = user_id or p.user.id
    need = "cashbox.close" if uid != p.user.id else "payment.collect"
    if not (p.can(need) or p.can("cashbox.close")):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, detail={"code": "forbidden", "missing": [need]}
        )
    return uid


def _closing_out(db: Session, c: ClosingOut | CashClosing) -> ClosingOut:
    o = ClosingOut.model_validate(c)
    names = _names(db, {c.user_id, c.closed_by})
    o.user_name, o.closed_by_name = names.get(c.user_id), names.get(c.closed_by)
    return o


@router.get("/cash-box/current", response_model=BoxOut)
def current_box(
    db: DbSession, p: Principal = Depends(require()), user_id: int | None = None
) -> BoxOut:
    uid = _box_user(p, user_id)
    last = ledger.last_closing(db, uid)
    now = db.scalar(select(func.clock_timestamp()))
    return BoxOut(
        user_id=uid,
        user_name=_names(db, {uid}).get(uid),
        totals=ledger.box_totals(db, uid, last.to_at if last else None, now),
        last_closing=_closing_out(db, last) if last else None,
    )


class OpenBoxOut(BaseModel):
    user_id: int
    user_name: str | None
    since: datetime | None
    count: int
    net_total: Money


@router.get("/cash-box/open", response_model=list[OpenBoxOut])
def open_boxes(db: DbSession, _: Principal = Depends(require("cashbox.close"))) -> list[OpenBoxOut]:
    """Users with money movements since their last closing."""
    last = (
        select(CashClosing.user_id, func.max(CashClosing.to_at).label("to_at"))
        .group_by(CashClosing.user_id)
        .subquery()
    )
    rows = db.execute(
        select(Receipt.received_by, func.min(Receipt.received_at), func.count())
        .outerjoin(last, last.c.user_id == Receipt.received_by)
        .where(or_(last.c.to_at.is_(None), Receipt.received_at > last.c.to_at))
        .group_by(Receipt.received_by)
    ).all()
    names = _names(db, {r[0] for r in rows})
    now = db.scalar(select(func.clock_timestamp()))
    out = []
    for uid, since, n in rows:
        lc = ledger.last_closing(db, uid)
        t = ledger.box_totals(db, uid, lc.to_at if lc else None, now)
        out.append(
            OpenBoxOut(
                user_id=uid,
                user_name=names.get(uid),
                since=since,
                count=n,
                net_total=Decimal(t["net"]["total"]),
            )
        )
    return out


class CloseIn(BaseModel):
    user_id: int | None = None
    note: str = Field("", max_length=1000)


@router.post("/cash-box/close", response_model=ClosingOut, status_code=201)
def close_box(body: CloseIn, db: DbSession, p: Principal = Depends(require())) -> ClosingOut:
    uid = _box_user(p, body.user_id)
    c = ledger.close_box(db, uid, body.note, p)
    db.commit()
    return _closing_out(db, c)


@router.get("/cash-box/closings", response_model=list[ClosingOut])
def list_closings(
    db: DbSession,
    p: Principal = Depends(require()),
    user_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[ClosingOut]:
    stmt = select(CashClosing)
    if not p.can("cashbox.close"):
        _box_user(p, None)
        stmt = stmt.where(CashClosing.user_id == p.user.id)
    elif user_id:
        stmt = stmt.where(CashClosing.user_id == user_id)
    return [
        _closing_out(db, c)
        for c in db.scalars(stmt.order_by(CashClosing.to_at.desc()).limit(limit))
    ]


@router.get("/cash-box/closings/{cid}", response_model=ClosingOut)
def get_closing(cid: int, db: DbSession, p: Principal = Depends(require())) -> ClosingOut:
    c = db.get(CashClosing, cid)
    if c is None:
        raise not_found()
    _box_user(p, c.user_id)
    return _closing_out(db, c)
