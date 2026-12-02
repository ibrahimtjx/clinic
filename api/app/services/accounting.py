"""Double-entry bookkeeping (M13, owner 2026-12-02).

The clinic's money documents are posted to the journal automatically, once each, by `sync()`:

- Invoice:      Dr patient receivables (patient share), Dr insurance receivables (insurer share)
                Cr medical revenue (net), Cr output VAT (VAT)
- Credit note:  the reverse of the invoice part it credits
- Payment:      Dr cash / cards / bank / patient deposits (by method), Cr patient receivables
- Deposit:      Dr cash / cards / bank, Cr patient deposits
- Refund:       of a credit note: Dr patient receivables; of money on account: Dr patient
                deposits; Cr the method it went out by (cash, bank, or kept on account)

The accountant adds expenses, transfers and manual entries. Entries are never changed: a mistake is
fixed by a reversing entry. Nothing can be entered on or before the books' lock date.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import exists, func, select, text
from sqlalchemy.orm import Session

from app.models import (
    Account,
    CreditNote,
    Invoice,
    JournalEntry,
    JournalLine,
    Receipt,
    ReceiptPayment,
    Setting,
)

RIYADH = ZoneInfo("Asia/Riyadh")
ZERO = Decimal(0)
SYNC_LOCK = 7_310_013  # pg advisory lock: one sync at a time
METHOD_ACCOUNT = {
    "cash": "cash",
    "mada": "card",
    "credit_card": "card",
    "bank_transfer": "bank",
    "deposit": "patient_deposits",
}
# Normal side of each account type: balance = debit - credit for these, credit - debit otherwise.
DEBIT_TYPES = ("asset", "expense")


def err(code: str, http: int = status.HTTP_422_UNPROCESSABLE_CONTENT, **extra) -> HTTPException:
    return HTTPException(http, detail={"code": code, **extra})


class AccountingSettings(BaseModel):
    lock_date: date | None = None  # nothing can be entered on or before this date


SETTINGS_KEY = "accounting"


def get_settings(db: Session) -> AccountingSettings:
    row = db.get(Setting, SETTINGS_KEY)
    return AccountingSettings(**(row.value_json if row else {}))


def check_open(db: Session, when: date) -> None:
    lock = get_settings(db).lock_date
    if lock and when <= lock:
        raise err("period_locked", lock_date=lock.isoformat())


class Accounts:
    """System accounts by key, looked up once per request."""

    def __init__(self, db: Session):
        self._ids = dict(
            db.execute(
                select(Account.system_key, Account.id).where(Account.system_key.isnot(None))
            ).all()
        )

    def __getitem__(self, key: str) -> int:
        return self._ids[key]


@dataclass
class Line:
    account_id: int
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    memo: str = ""
    patient_id: int | None = None
    doctor_id: int | None = None


def local_day(at: datetime) -> date:
    return at.astimezone(RIYADH).date()


def post(
    db: Session,
    entry_date: date,
    description: str,
    source: str,
    lines: list[Line],
    user_id: int | None,
    source_id: int | None = None,
    reverses_id: int | None = None,
) -> JournalEntry:
    from app.services import numbering

    lines = [ln for ln in lines if ln.debit or ln.credit]
    for ln in lines:
        if ln.debit < 0 or ln.credit < 0 or (ln.debit and ln.credit):
            raise err("bad_line", account_id=ln.account_id)
    debit = sum((ln.debit for ln in lines), ZERO)
    credit = sum((ln.credit for ln in lines), ZERO)
    if len(lines) < 2 or debit != credit or debit == 0:
        raise err("entry_not_balanced", debit=f"{debit:.2f}", credit=f"{credit:.2f}")
    entry = JournalEntry(
        entry_no=numbering.allocate(db, "journal"),
        entry_date=entry_date,
        description=description.strip(),
        source=source,
        source_id=source_id,
        reverses_id=reverses_id,
        created_by=user_id,
    )
    db.add(entry)
    db.flush()
    for ln in lines:
        db.add(
            JournalLine(
                entry_id=entry.id,
                account_id=ln.account_id,
                debit=ln.debit,
                credit=ln.credit,
                memo=ln.memo,
                patient_id=ln.patient_id,
                doctor_id=ln.doctor_id,
            )
        )
    db.flush()
    return entry


def reverse(
    db: Session, entry: JournalEntry, when: date, reason: str, user_id: int
) -> JournalEntry:
    if entry.reverses_id is not None:
        raise err("cannot_reverse_reversal", status.HTTP_409_CONFLICT)
    if db.scalar(select(JournalEntry.id).where(JournalEntry.reverses_id == entry.id)):
        raise err("already_reversed", status.HTTP_409_CONFLICT)
    check_open(db, when)
    lines = [
        Line(ln.account_id, ln.credit, ln.debit, ln.memo, ln.patient_id, ln.doctor_id)
        for ln in db.scalars(select(JournalLine).where(JournalLine.entry_id == entry.id))
    ]
    return post(
        db,
        when,
        f"عكس القيد {entry.entry_no}: {reason.strip()}",
        entry.source,
        lines,
        user_id,
        source_id=entry.source_id,
        reverses_id=entry.id,
    )


# ---------------------------------------------------------------- automatic postings
def _unposted(model, source: str):
    return ~exists().where(
        JournalEntry.source == source,
        JournalEntry.source_id == model.id,
        JournalEntry.reverses_id.is_(None),
    )


def _post_invoice(db: Session, a: Accounts, inv: Invoice) -> None:
    memo = f"{inv.invoice_no} · {inv.buyer_name_ar}"
    post(
        db,
        local_day(inv.issued_at),
        f"فاتورة {inv.invoice_no}",
        "invoice",
        [
            Line(a["patient_ar"], debit=inv.patient_share, memo=memo, patient_id=inv.patient_id),
            Line(
                a["insurance_ar"], debit=inv.insurance_share, memo=memo, patient_id=inv.patient_id
            ),
            Line(a["revenue"], credit=inv.net, memo=memo, doctor_id=inv.doctor_id),
            Line(a["output_vat"], credit=inv.vat, memo=memo),
        ],
        None,
        source_id=inv.id,
    )


def _post_credit_note(db: Session, a: Accounts, cn: CreditNote, inv_no: str, doctor_id) -> None:
    memo = f"{cn.credit_note_no} ← {inv_no}"
    post(
        db,
        local_day(cn.issued_at),
        f"إشعار دائن {cn.credit_note_no}",
        "credit_note",
        [
            Line(a["revenue"], debit=cn.net, memo=memo, doctor_id=doctor_id),
            Line(a["output_vat"], debit=cn.vat, memo=memo),
            Line(a["insurance_ar"], credit=cn.insurance_share, memo=memo, patient_id=cn.patient_id),
            Line(a["patient_ar"], credit=cn.patient_share, memo=memo, patient_id=cn.patient_id),
        ],
        None,
        source_id=cn.id,
    )


_KIND_AR = {"payment": "دفعة", "installment": "قسط", "deposit": "دفعة مقدمة", "refund": "استرداد"}


def _post_receipt(db: Session, a: Accounts, r: Receipt, pays: list[ReceiptPayment]) -> None:
    memo = r.receipt_no
    by_method = [
        Line(
            a[METHOD_ACCOUNT[x.method]],
            memo=f"{memo} {x.reference}".strip(),
            patient_id=r.patient_id,
        )
        for x in pays
    ]
    if r.kind == "refund":
        for ln, x in zip(by_method, pays, strict=True):
            ln.credit = x.amount
        other = a["patient_ar"] if r.credit_note_id else a["patient_deposits"]
        lines = [Line(other, debit=r.total, memo=memo, patient_id=r.patient_id), *by_method]
    else:
        for ln, x in zip(by_method, pays, strict=True):
            ln.debit = x.amount
        other = a["patient_deposits"] if r.kind == "deposit" else a["patient_ar"]
        lines = [*by_method, Line(other, credit=r.total, memo=memo, patient_id=r.patient_id)]
    # Paying from money on account and refunding to it are both on the deposits account:
    # net them so an entry never debits and credits the same account.
    post(
        db,
        local_day(r.received_at),
        f"{_KIND_AR.get(r.kind, r.kind)} {r.receipt_no}",
        "receipt",
        _net(lines),
        None,
        source_id=r.id,
    )


def _net(lines: list[Line]) -> list[Line]:
    out: dict[int, Line] = {}
    for ln in lines:
        cur = out.get(ln.account_id)
        if cur is None:
            out[ln.account_id] = Line(
                ln.account_id, ln.debit, ln.credit, ln.memo, ln.patient_id, ln.doctor_id
            )
            continue
        amount = cur.debit - cur.credit + ln.debit - ln.credit
        cur.debit, cur.credit = max(ZERO, amount), max(ZERO, -amount)
    return [ln for ln in out.values() if ln.debit or ln.credit]


def sync(db: Session) -> int:
    """Post every money document not posted yet, oldest first. Returns how many were posted."""
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SYNC_LOCK})
    a = Accounts(db)
    n = 0
    for inv in db.scalars(
        select(Invoice).where(Invoice.total > 0, _unposted(Invoice, "invoice")).order_by(Invoice.id)
    ):
        _post_invoice(db, a, inv)
        n += 1
    for cn, inv_no, doctor_id in db.execute(
        select(CreditNote, Invoice.invoice_no, Invoice.doctor_id)
        .join(Invoice, Invoice.id == CreditNote.invoice_id)
        .where(CreditNote.total > 0, _unposted(CreditNote, "credit_note"))
        .order_by(CreditNote.id)
    ):
        _post_credit_note(db, a, cn, inv_no, doctor_id)
        n += 1
    receipts = list(
        db.scalars(select(Receipt).where(_unposted(Receipt, "receipt")).order_by(Receipt.id))
    )
    if receipts:
        pays: dict[int, list[ReceiptPayment]] = {}
        for x in db.scalars(
            select(ReceiptPayment)
            .where(ReceiptPayment.receipt_id.in_([r.id for r in receipts]))
            .order_by(ReceiptPayment.id)
        ):
            pays.setdefault(x.receipt_id, []).append(x)
        for r in receipts:
            lines_ok = pays.get(r.id)
            if lines_ok:
                _post_receipt(db, a, r, lines_ok)
                n += 1
    return n


# ---------------------------------------------------------------- balances
def balances(
    db: Session, upto: date | None = None, since: date | None = None
) -> dict[int, tuple[Decimal, Decimal]]:
    """(debit, credit) per account for entries dated in [since, upto]."""
    stmt = (
        select(JournalLine.account_id, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .group_by(JournalLine.account_id)
    )
    if upto:
        stmt = stmt.where(JournalEntry.entry_date <= upto)
    if since:
        stmt = stmt.where(JournalEntry.entry_date >= since)
    return {i: (d or ZERO, c or ZERO) for i, d, c in db.execute(stmt)}


def signed(acct_type: str, debit: Decimal, credit: Decimal) -> Decimal:
    """The balance on the account's normal side (assets and expenses debit, the rest credit)."""
    return debit - credit if acct_type in DEBIT_TYPES else credit - debit
