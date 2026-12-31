"""Accounting screens (M13): overview, chart of accounts, journal, transfers, expenses, lock date.

Only admin, the manager and the accountant (`accounting.view` / `accounting.edit`).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field, PlainSerializer
from sqlalchemy import func, or_, select

from app.audit import log_event
from app.crud import not_found, updater_name
from app.deps import DbSession, Principal, check_version, require
from app.models import Account, Expense, JournalEntry, JournalLine, Setting, User
from app.services import accounting as acc
from app.services.accounting import Line, err

router = APIRouter(prefix="/accounting", tags=["accounting"])
View = Depends(require("accounting.view"))
Edit = Depends(require("accounting.edit"))
Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]
AmountIn = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
ZERO = Decimal(0)
PAID_FROM = ("bank", "cash", "suppliers", "capital")
MANUAL_SOURCES = ("manual", "opening", "transfer")


def _sync(db) -> None:
    """Post documents issued since the last look (cheap when nothing is new)."""
    if acc.sync(db):
        db.commit()


# ---------------------------------------------------------------- overview
class OverviewOut(BaseModel):
    cash: Money
    card: Money
    bank: Money
    patient_ar: Money
    insurance_ar: Money
    patient_deposits: Money
    vat_payable: Money  # output VAT - input VAT not yet paid
    month_revenue: Money
    month_expenses: Money
    month_profit: Money
    lock_date: date | None


@router.get("/overview", response_model=OverviewOut)
def overview(db: DbSession, _: Principal = View) -> OverviewOut:
    _sync(db)
    keys = acc.Accounts(db)
    types = dict(db.execute(select(Account.id, Account.type)).all())
    total = acc.balances(db)

    def bal(key: str) -> Decimal:
        i = keys[key]
        d, c = total.get(i, (ZERO, ZERO))
        return acc.signed(types[i], d, c)

    today = db.scalar(select(func.current_date()))
    month = acc.balances(db, since=today.replace(day=1))
    rev = sum((c - d for i, (d, c) in month.items() if types[i] == "revenue"), ZERO)
    exp = sum((d - c for i, (d, c) in month.items() if types[i] == "expense"), ZERO)
    return OverviewOut(
        cash=bal("cash"),
        card=bal("card"),
        bank=bal("bank"),
        patient_ar=bal("patient_ar"),
        insurance_ar=bal("insurance_ar"),
        patient_deposits=bal("patient_deposits"),
        vat_payable=bal("output_vat") - bal("input_vat") + bal("vat_due"),
        month_revenue=rev,
        month_expenses=exp,
        month_profit=rev - exp,
        lock_date=acc.get_settings(db).lock_date,
    )


# ---------------------------------------------------------------- chart of accounts
class AccountOut(BaseModel):
    id: int
    code: str
    name_ar: str
    name_en: str
    type: str
    system_key: str | None
    is_expense_category: bool
    is_active: bool
    version: int
    debit: Money = ZERO
    credit: Money = ZERO
    balance: Money = ZERO


class AccountIn(BaseModel):
    code: str = Field(pattern=r"^\d{3,10}$")
    name_ar: str = Field(min_length=1, max_length=150)
    name_en: str = Field("", max_length=150)
    type: Literal["asset", "liability", "equity", "revenue", "expense"]
    is_expense_category: bool = False


class AccountUpdate(BaseModel):
    version: int
    name_ar: str = Field(min_length=1, max_length=150)
    name_en: str = Field("", max_length=150)
    is_expense_category: bool = False
    is_active: bool = True


def _account_out(a: Account, bal: dict) -> AccountOut:
    d, c = bal.get(a.id, (ZERO, ZERO))
    return AccountOut(
        id=a.id,
        code=a.code,
        name_ar=a.name_ar,
        name_en=a.name_en,
        type=a.type,
        system_key=a.system_key,
        is_expense_category=a.is_expense_category,
        is_active=a.is_active,
        version=a.version,
        debit=d,
        credit=c,
        balance=acc.signed(a.type, d, c),
    )


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(db: DbSession, _: Principal = View) -> list[AccountOut]:
    _sync(db)
    bal = acc.balances(db)
    return [_account_out(a, bal) for a in db.scalars(select(Account).order_by(Account.code))]


@router.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(body: AccountIn, db: DbSession, p: Principal = Edit) -> AccountOut:
    if db.scalar(select(Account.id).where(Account.code == body.code)):
        raise err("code_taken", status.HTTP_409_CONFLICT)
    a = Account(**body.model_dump(), created_by=p.user.id, updated_by=p.user.id)
    a.is_expense_category = body.is_expense_category and body.type in ("expense", "asset")
    db.add(a)
    db.commit()
    return _account_out(a, {})


@router.put("/accounts/{aid}", response_model=AccountOut)
def update_account(aid: int, body: AccountUpdate, db: DbSession, p: Principal = Edit) -> AccountOut:
    a = db.get(Account, aid)
    if a is None:
        raise not_found()
    check_version(a.version, body.version, updater_name(db, a), a.updated_at)
    if a.system_key and not body.is_active:
        raise err("system_account")
    a.name_ar, a.name_en, a.is_active = body.name_ar.strip(), body.name_en.strip(), body.is_active
    a.is_expense_category = body.is_expense_category and a.type in ("expense", "asset")
    a.updated_by = p.user.id
    db.commit()
    return _account_out(a, acc.balances(db))


# ---------------------------------------------------------------- journal
class LineOut(BaseModel):
    account_id: int
    account_code: str
    account_name_ar: str
    account_name_en: str
    debit: Money
    credit: Money
    memo: str


class EntryOut(BaseModel):
    id: int
    entry_no: str
    entry_date: date
    description: str
    source: str
    source_id: int | None
    reverses_id: int | None
    reversed_by_id: int | None = None
    reversed_by_no: str | None = None
    created_at: datetime
    created_by_name: str | None = None
    amount: Money = ZERO
    lines: list[LineOut] = []


def _entries_out(db, entries: list[JournalEntry], with_lines: bool) -> list[EntryOut]:
    ids = [e.id for e in entries]
    if not ids:
        return []
    names = dict(
        db.execute(
            select(User.id, User.full_name_ar).where(
                User.id.in_({e.created_by for e in entries if e.created_by})
            )
        ).all()
    )
    rev = {
        r.reverses_id: r
        for r in db.scalars(select(JournalEntry).where(JournalEntry.reverses_id.in_(ids)))
    }
    lines: dict[int, list[LineOut]] = {}
    amounts: dict[int, Decimal] = dict(
        db.execute(
            select(JournalLine.entry_id, func.sum(JournalLine.debit))
            .where(JournalLine.entry_id.in_(ids))
            .group_by(JournalLine.entry_id)
        ).all()
    )
    if with_lines:
        for ln, a in db.execute(
            select(JournalLine, Account)
            .join(Account, Account.id == JournalLine.account_id)
            .where(JournalLine.entry_id.in_(ids))
            .order_by(JournalLine.id)
        ):
            lines.setdefault(ln.entry_id, []).append(
                LineOut(
                    account_id=a.id,
                    account_code=a.code,
                    account_name_ar=a.name_ar,
                    account_name_en=a.name_en,
                    debit=ln.debit,
                    credit=ln.credit,
                    memo=ln.memo,
                )
            )
    return [
        EntryOut(
            id=e.id,
            entry_no=e.entry_no,
            entry_date=e.entry_date,
            description=e.description,
            source=e.source,
            source_id=e.source_id,
            reverses_id=e.reverses_id,
            reversed_by_id=rev[e.id].id if e.id in rev else None,
            reversed_by_no=rev[e.id].entry_no if e.id in rev else None,
            created_at=e.created_at,
            created_by_name=names.get(e.created_by),
            amount=amounts.get(e.id, ZERO),
            lines=lines.get(e.id, []),
        )
        for e in entries
    ]


@router.get("/entries", response_model=list[EntryOut])
def list_entries(
    db: DbSession,
    _: Principal = View,
    date_from: date | None = None,
    date_to: date | None = None,
    account_id: int | None = None,
    source: str | None = None,
    q: str | None = Query(None, max_length=100),
    limit: int = Query(200, ge=1, le=1000),
) -> list[EntryOut]:
    _sync(db)
    stmt = select(JournalEntry)
    if date_from:
        stmt = stmt.where(JournalEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(JournalEntry.entry_date <= date_to)
    if source:
        stmt = stmt.where(JournalEntry.source == source)
    if account_id:
        stmt = stmt.where(
            JournalEntry.id.in_(
                select(JournalLine.entry_id).where(JournalLine.account_id == account_id)
            )
        )
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                JournalEntry.entry_no.ilike(like),
                JournalEntry.description.ilike(like),
                JournalEntry.id.in_(
                    select(JournalLine.entry_id).where(JournalLine.memo.ilike(like))
                ),
            )
        )
    entries = list(
        db.scalars(
            stmt.order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc()).limit(limit)
        )
    )
    return _entries_out(db, entries, with_lines=False)


@router.get("/entries/{eid}", response_model=EntryOut)
def get_entry(eid: int, db: DbSession, _: Principal = View) -> EntryOut:
    e = db.get(JournalEntry, eid)
    if e is None:
        raise not_found()
    return _entries_out(db, [e], with_lines=True)[0]


class LineIn(BaseModel):
    account_id: int
    debit: AmountIn = ZERO
    credit: AmountIn = ZERO
    memo: str = Field("", max_length=300)


class EntryIn(BaseModel):
    entry_date: date
    description: str = Field(min_length=3, max_length=500)
    lines: list[LineIn] = Field(min_length=2, max_length=100)
    opening: bool = False  # opening balances when the books start


def _active_accounts(db, ids: set[int]) -> dict[int, Account]:
    found = {a.id: a for a in db.scalars(select(Account).where(Account.id.in_(ids)))}
    for i in ids:
        if i not in found or not found[i].is_active:
            raise err("unknown_account", account_id=i)
    return found


@router.post("/entries", response_model=EntryOut, status_code=201)
def create_entry(body: EntryIn, db: DbSession, p: Principal = Edit) -> EntryOut:
    acc.check_open(db, body.entry_date)
    _active_accounts(db, {ln.account_id for ln in body.lines})
    e = acc.post(
        db,
        body.entry_date,
        body.description,
        "opening" if body.opening else "manual",
        [Line(ln.account_id, ln.debit, ln.credit, ln.memo.strip()) for ln in body.lines],
        p.user.id,
    )
    log_event(db, "create", "journal_entries", e.id, new={"entry_no": e.entry_no})
    db.commit()
    return _entries_out(db, [e], with_lines=True)[0]


class ReverseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    entry_date: date | None = None  # today when left out


@router.post("/entries/{eid}/reverse", response_model=EntryOut, status_code=201)
def reverse_entry(eid: int, body: ReverseIn, db: DbSession, p: Principal = Edit) -> EntryOut:
    e = db.get(JournalEntry, eid)
    if e is None:
        raise not_found()
    if e.source not in MANUAL_SOURCES:
        # Invoices are corrected with credit notes, expenses are cancelled on the expense.
        raise err("posted_from_document", status.HTTP_409_CONFLICT, source=e.source)
    when = body.entry_date or db.scalar(select(func.current_date()))
    r = acc.reverse(db, e, when, body.reason, p.user.id)
    log_event(db, "reverse", "journal_entries", e.id, new={"reversal": r.entry_no})
    db.commit()
    return _entries_out(db, [r], with_lines=True)[0]


class TransferIn(BaseModel):
    entry_date: date
    from_account_id: int
    to_account_id: int
    amount: AmountIn = Field(gt=0)
    memo: str = Field("", max_length=300)


@router.post("/transfers", response_model=EntryOut, status_code=201)
def transfer(body: TransferIn, db: DbSession, p: Principal = Edit) -> EntryOut:
    """Money moving between two accounts: cash to the bank, card settlements, paying VAT or GOSI,
    the owner putting money in."""
    if body.from_account_id == body.to_account_id:
        raise err("same_account")
    acct = _active_accounts(db, {body.from_account_id, body.to_account_id})
    acc.check_open(db, body.entry_date)
    src, dst = acct[body.from_account_id], acct[body.to_account_id]
    memo = body.memo.strip()
    e = acc.post(
        db,
        body.entry_date,
        memo or f"تحويل من {src.name_ar} إلى {dst.name_ar}",
        "transfer",
        [Line(dst.id, debit=body.amount, memo=memo), Line(src.id, credit=body.amount, memo=memo)],
        p.user.id,
    )
    log_event(db, "create", "journal_entries", e.id, new={"entry_no": e.entry_no, "transfer": True})
    db.commit()
    return _entries_out(db, [e], with_lines=True)[0]


# ---------------------------------------------------------------- expenses
class ExpenseIn(BaseModel):
    expense_date: date
    account_id: int
    paid_from_id: int | None = None  # the bank when left out
    supplier_name: str = Field("", max_length=200)
    supplier_vat_no: str = Field("", pattern=r"^(\d{15})?$")
    supplier_invoice_no: str = Field("", max_length=50)
    description: str = Field("", max_length=1000)
    net: AmountIn
    vat: AmountIn = ZERO


class ExpenseOut(BaseModel):
    id: int
    expense_date: date
    account_id: int
    account_name_ar: str
    account_name_en: str
    paid_from_id: int
    paid_from_name_ar: str
    paid_from_name_en: str
    supplier_name: str
    supplier_vat_no: str
    supplier_invoice_no: str
    description: str
    net: Money
    vat: Money
    total: Money
    entry_id: int | None
    entry_no: str | None = None
    cancelled_at: datetime | None
    cancel_reason: str
    created_by_name: str | None = None


def _expenses_out(db, rows: list[Expense]) -> list[ExpenseOut]:
    if not rows:
        return []
    accts = {
        a.id: a
        for a in db.scalars(
            select(Account).where(
                Account.id.in_({r.account_id for r in rows} | {r.paid_from_id for r in rows})
            )
        )
    }
    nos = dict(
        db.execute(
            select(JournalEntry.id, JournalEntry.entry_no).where(
                JournalEntry.id.in_({r.entry_id for r in rows if r.entry_id})
            )
        ).all()
    )
    users = dict(
        db.execute(
            select(User.id, User.full_name_ar).where(
                User.id.in_({r.created_by for r in rows if r.created_by})
            )
        ).all()
    )
    return [
        ExpenseOut(
            id=r.id,
            expense_date=r.expense_date,
            account_id=r.account_id,
            account_name_ar=accts[r.account_id].name_ar,
            account_name_en=accts[r.account_id].name_en,
            paid_from_id=r.paid_from_id,
            paid_from_name_ar=accts[r.paid_from_id].name_ar,
            paid_from_name_en=accts[r.paid_from_id].name_en,
            supplier_name=r.supplier_name,
            supplier_vat_no=r.supplier_vat_no,
            supplier_invoice_no=r.supplier_invoice_no,
            description=r.description,
            net=r.net,
            vat=r.vat,
            total=r.total,
            entry_id=r.entry_id,
            entry_no=nos.get(r.entry_id),
            cancelled_at=r.cancelled_at,
            cancel_reason=r.cancel_reason,
            created_by_name=users.get(r.created_by),
        )
        for r in rows
    ]


@router.get("/expenses", response_model=list[ExpenseOut])
def list_expenses(
    db: DbSession,
    _: Principal = View,
    date_from: date | None = None,
    date_to: date | None = None,
    account_id: int | None = None,
    limit: int = Query(500, ge=1, le=2000),
) -> list[ExpenseOut]:
    stmt = select(Expense)
    if date_from:
        stmt = stmt.where(Expense.expense_date >= date_from)
    if date_to:
        stmt = stmt.where(Expense.expense_date <= date_to)
    if account_id:
        stmt = stmt.where(Expense.account_id == account_id)
    rows = list(
        db.scalars(stmt.order_by(Expense.expense_date.desc(), Expense.id.desc()).limit(limit))
    )
    return _expenses_out(db, rows)


@router.post("/expenses", response_model=ExpenseOut, status_code=201)
def create_expense(body: ExpenseIn, db: DbSession, p: Principal = Edit) -> ExpenseOut:
    keys = acc.Accounts(db)
    paid_from = body.paid_from_id or keys["bank"]
    acct = _active_accounts(db, {body.account_id, paid_from})
    if acct[body.account_id].type not in ("expense", "asset"):
        raise err("not_expense_account")
    if acct[paid_from].system_key not in PAID_FROM:
        raise err("not_payment_account")
    if body.net + body.vat <= 0:
        raise err("amount_required")
    if body.vat > 0 and not body.supplier_vat_no:
        # Input VAT is claimed only with the supplier's tax invoice (ZATCA).
        raise err("supplier_vat_required")
    acc.check_open(db, body.expense_date)
    x = Expense(
        **body.model_dump(exclude={"paid_from_id"}),
        paid_from_id=paid_from,
        total=body.net + body.vat,
        created_by=p.user.id,
        updated_by=p.user.id,
    )
    x.supplier_name, x.description = x.supplier_name.strip(), x.description.strip()
    db.add(x)
    db.flush()
    label = " · ".join(
        s for s in (acct[body.account_id].name_ar, x.supplier_name, x.supplier_invoice_no) if s
    )
    e = acc.post(
        db,
        x.expense_date,
        f"مصروف: {label}",
        "expense",
        [
            Line(body.account_id, debit=body.net, memo=x.description),
            Line(keys["input_vat"], debit=body.vat, memo=x.supplier_vat_no),
            Line(paid_from, credit=x.total, memo=x.supplier_name),
        ],
        p.user.id,
        source_id=x.id,
    )
    x.entry_id = e.id
    db.commit()
    return _expenses_out(db, [x])[0]


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/expenses/{xid}/cancel", response_model=ExpenseOut)
def cancel_expense(xid: int, body: CancelIn, db: DbSession, p: Principal = Edit) -> ExpenseOut:
    x = db.get(Expense, xid, with_for_update=True)
    if x is None:
        raise not_found()
    if x.cancelled_at:
        raise err("already_cancelled", status.HTTP_409_CONFLICT)
    when = db.scalar(select(func.current_date()))
    if x.entry_id:
        acc.reverse(db, db.get(JournalEntry, x.entry_id), when, body.reason, p.user.id)
    x.cancelled_at = db.scalar(select(func.now()))
    x.cancelled_by = p.user.id
    x.cancel_reason = body.reason.strip()
    x.updated_by = p.user.id
    db.commit()
    return _expenses_out(db, [x])[0]


# ---------------------------------------------------------------- settings
class SettingsIn(BaseModel):
    lock_date: date | None = None


@router.get("/settings", response_model=acc.AccountingSettings)
def get_settings(db: DbSession, _: Principal = View) -> acc.AccountingSettings:
    return acc.get_settings(db)


@router.put("/settings", response_model=acc.AccountingSettings)
def put_settings(body: SettingsIn, db: DbSession, p: Principal = Edit) -> acc.AccountingSettings:
    """Lock the books up to a date (e.g. after the VAT return or the year's statements)."""
    row = db.get(Setting, acc.SETTINGS_KEY)
    value = acc.AccountingSettings(lock_date=body.lock_date).model_dump(mode="json")
    if row is None:
        db.add(Setting(key=acc.SETTINGS_KEY, value_json=value, updated_by=p.user.id))
    else:
        row.value_json, row.updated_by = value, p.user.id
    db.commit()
    return acc.get_settings(db)
