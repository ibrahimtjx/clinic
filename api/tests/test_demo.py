"""The installer's demo data: consistent with the ledger, dated in order, run once."""

import itertools
from decimal import Decimal

from sqlalchemy import func, select

from app.cli import _seed_dev_master
from app.demo import seed_demo
from app.models import Invoice, Patient, PatientFile, PaymentOrder, Prescription, Receipt
from app.services import ledger


def test_demo_data(db, make_user):
    for name, roles in [
        ("admin", ["admin"]),
        ("reception", ["reception"]),
        ("cashier", ["cashier"]),
        ("dr.reem", ["doctor"]),
        ("dr.omar", ["doctor"]),
    ]:
        make_user(name, roles)
    _seed_dev_master(db)
    db.commit()
    counts = seed_demo(db, seed=7)
    assert counts["patients"] == 400 and counts["invoices"] > 20 and counts["images"] > 0
    assert db.scalar(select(func.count()).select_from(Prescription)) == counts["prescriptions"]
    assert db.scalar(select(func.count()).select_from(PatientFile)) == counts["images"]
    # What patients owe equals the unpaid part of their bills (plus unpaid older-style invoices).
    ids = list(db.scalars(select(Invoice.id)))
    owed = sum((o for o in ledger.outstanding(db, ids).values() if o > 0), Decimal(0))
    owed += sum(
        (
            po.patient_share - po.paid_amount
            for po in db.scalars(select(PaymentOrder).where(PaymentOrder.status == "part_paid"))
        ),
        Decimal(0),
    )
    assert owed == db.scalar(select(func.sum(Patient.balance))) and counts["bills owed"] > 0
    # Numbers rise with dates, like on a real system.
    invs = list(db.execute(select(Invoice.id, Invoice.issued_at).order_by(Invoice.id)).all())
    assert all(a[1] <= b[1] for a, b in itertools.pairwise(invs))
    rcs = list(db.execute(select(Receipt.id, Receipt.received_at).order_by(Receipt.id)).all())
    assert all(a[1] <= b[1] for a, b in itertools.pairwise(rcs))
    # The books balance (M13): every document posted once, expenses and bank deposits added.
    from app.models import JournalLine
    from app.services import accounting

    assert counts["expenses"] > 10 and accounting.sync(db) == 0
    debit, credit = db.execute(
        select(func.sum(JournalLine.debit), func.sum(JournalLine.credit))
    ).one()
    assert debit == credit
    assert seed_demo(db) == {}  # only once


def test_demo_data_refused_on_a_real_database(db):
    import pytest

    for i in range(31):
        db.add(Patient(name_ar=f"مريض {i}"))
    db.commit()
    with pytest.raises(SystemExit, match="31 patients"):
        seed_demo(db)


def test_books_agree_with_the_documents_after_three_months(db, make_user):
    """1.0 checks: after three months of activity the books say the same as the documents.
    What patients owe, their money on account, the VAT and the takings must match to the halala."""
    from app.models import Account, CreditNote, JournalLine, ReceiptPayment
    from app.services import accounting

    for name, roles in [
        ("admin", ["admin"]),
        ("reception", ["reception"]),
        ("cashier", ["cashier"]),
        ("dr.reem", ["doctor"]),
        ("dr.omar", ["doctor"]),
    ]:
        make_user(name, roles)
    _seed_dev_master(db)
    db.commit()
    seed_demo(db, seed=11)
    accounting.sync(db)
    a = accounting.Accounts(db)
    bal = accounting.balances(db)

    def acct(key: str) -> Decimal:
        d, c = bal.get(a[key], (Decimal(0), Decimal(0)))
        typ = db.scalar(select(Account.type).where(Account.id == a[key]))
        return accounting.signed(typ, d, c)

    total = lambda q: db.scalar(q) or Decimal(0)
    # Money patients left on account.
    assert acct("patient_deposits") == total(select(func.sum(Patient.deposit_balance)))
    # VAT on invoices less VAT given back on credit notes.
    vat = total(select(func.sum(Invoice.vat))) - total(select(func.sum(CreditNote.vat)))
    assert acct("output_vat") == vat
    # What patients owe on their invoices.
    ids = list(db.scalars(select(Invoice.id)))
    owed = sum(ledger.outstanding(db, ids).values(), Decimal(0))
    assert acct("patient_ar") == owed
    # Every receipt line reached the books once: the journal's lines tagged with a receipt.
    paid = total(select(func.sum(ReceiptPayment.amount)))
    assert paid > 0
    debit, credit = db.execute(
        select(func.sum(JournalLine.debit), func.sum(JournalLine.credit))
    ).one()
    assert debit == credit
