"""Accounting: chart of accounts, journal and expenses (owner, 2026-12-02; milestone M13).

Every money document of the clinic (invoice, credit note, receipt) is posted to the journal once,
automatically. The accountant adds expenses, transfers between cash and the bank, and manual
entries. Journal entries and lines are append-only (the same trigger as issued invoices): a
mistake is fixed by a reversing entry.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, VersionMixin
from app.models.ledger import MONEY, ZERO

ACCOUNT_TYPES = ("asset", "liability", "equity", "revenue", "expense")
ENTRY_SOURCES = (
    "manual",
    "opening",
    "invoice",
    "credit_note",
    "receipt",
    "expense",
    "transfer",
    "payroll",
)
JOURNAL_TABLES = ("journal_entries", "journal_lines")


class Account(TimestampMixin, VersionMixin, Base):
    __tablename__ = "accounts"
    __audited__ = True
    __table_args__ = (
        CheckConstraint(
            "type IN ('asset','liability','equity','revenue','expense')", name="ck_account_type"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name_ar: Mapped[str] = mapped_column(String(150))
    name_en: Mapped[str] = mapped_column(String(150), default="", server_default="")
    type: Mapped[str] = mapped_column(String(10))
    # Accounts the system posts to (cash, bank, VAT, revenue...) have a key; they cannot be
    # deactivated or change type.
    system_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    # Shown in the expense form's category list.
    is_expense_category: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint(
            "source IN ('manual','opening','invoice','credit_note','receipt','expense',"
            "'transfer','payroll')",
            name="ck_journal_source",
        ),
        # A document is posted once (its reversal points back with reverses_id).
        Index(
            "ux_journal_source",
            "source",
            "source_id",
            unique=True,
            postgresql_where=text("source_id IS NOT NULL AND reverses_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entry_no: Mapped[str] = mapped_column(String(30), unique=True)
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[int | None] = mapped_column(BigInteger)
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint(
            "debit >= 0 AND credit >= 0 AND (debit = 0) <> (credit = 0)", name="ck_journal_side"
        ),
        Index("ix_journal_lines_account", "account_id", "entry_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    debit: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default="0")
    credit: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default="0")
    memo: Mapped[str] = mapped_column(Text, default="", server_default="")
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"))
    doctor_id: Mapped[int | None] = mapped_column(ForeignKey("doctors.id"))


class Expense(TimestampMixin, VersionMixin, Base):
    """A bill the clinic paid (rent, electricity, lab, supplies...), with the supplier's VAT."""

    __tablename__ = "expenses"
    __audited__ = True
    __table_args__ = (
        CheckConstraint("net >= 0 AND vat >= 0 AND total = net + vat AND total > 0", name="ck_exp"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    expense_date: Mapped[date] = mapped_column(Date, index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))  # the category
    paid_from_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))  # bank or cash
    supplier_name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    supplier_vat_no: Mapped[str] = mapped_column(String(15), default="", server_default="")
    supplier_invoice_no: Mapped[str] = mapped_column(String(50), default="", server_default="")
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    net: Mapped[Decimal] = mapped_column(MONEY)
    vat: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default="0")
    total: Mapped[Decimal] = mapped_column(MONEY)
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    cancel_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
