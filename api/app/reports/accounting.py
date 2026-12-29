"""Accounting reports (M13): trial balance, general ledger, income statement, balance sheet,
VAT return and expenses. Only for `accounting.view` (admin, manager, accountant)."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    CreditNote,
    CreditNoteLine,
    Expense,
    Invoice,
    InvoiceLine,
    JournalEntry,
    JournalLine,
)
from app.reports.engine import Col, Filters, Item, Report, Section, report, within
from app.services import accounting as acc

ZERO = Decimal(0)
PERMS = ("accounting.view",)
TYPE_AR = {
    "asset": "الأصول",
    "liability": "الالتزامات",
    "equity": "حقوق الملكية",
    "revenue": "الإيرادات",
    "expense": "المصروفات",
}
TYPE_EN = {
    "asset": "Assets",
    "liability": "Liabilities",
    "equity": "Equity",
    "revenue": "Revenue",
    "expense": "Expenses",
}


def _ready(db: Session) -> list[Account]:
    """Post anything new first, so the books include today's documents."""
    if acc.sync(db):
        db.commit()
    return list(db.scalars(select(Account).order_by(Account.code)))


def _today(db: Session) -> date:
    return db.scalar(select(func.current_date()))


def _name(a: Account) -> tuple[str, str]:
    return a.name_ar, a.name_en or a.name_ar


# ---------------------------------------------------------------- trial balance
@report(
    key="trial_balance",
    ar="ميزان المراجعة",
    en="Trial balance",
    group="accounting",
    perms=PERMS,
    filters=("date_range",),
    description_ar="رصيد كل حساب في بداية الفترة وحركته ورصيده في نهايتها.",
    description_en="Each account's opening balance, movements and closing balance.",
)
def trial_balance(db: Session, f: Filters) -> Report:
    accounts = _ready(db)
    end = f.date_to or _today(db)
    before = acc.balances(db, upto=f.date_from - timedelta(days=1)) if f.date_from else {}
    period = acc.balances(db, upto=end, since=f.date_from)
    rows = []
    td = tc = ZERO
    for a in accounts:
        od, oc = before.get(a.id, (ZERO, ZERO))
        d, c = period.get(a.id, (ZERO, ZERO))
        if not (od or oc or d or c):
            continue
        close = (od + d) - (oc + c)
        td, tc = td + d, tc + c
        rows.append(
            {
                "code": a.code,
                "account": a.name_ar,
                "account_en": a.name_en,
                "opening": od - oc,
                "debit": d,
                "credit": c,
                "closing_debit": close if close > 0 else ZERO,
                "closing_credit": -close if close < 0 else ZERO,
            }
        )
    cd = sum((r["closing_debit"] for r in rows), ZERO)
    cc = sum((r["closing_credit"] for r in rows), ZERO)
    return Report(
        sections=[
            Section(
                "accounts",
                "الحسابات",
                "Accounts",
                [
                    Col("code", "رقم الحساب", "Code"),
                    Col("account", "الحساب", "Account"),
                    Col("opening", "رصيد أول المدة (مدين +)", "Opening (debit +)", "money"),
                    Col("debit", "مدين", "Debit", "money"),
                    Col("credit", "دائن", "Credit", "money"),
                    Col("closing_debit", "رصيد مدين", "Closing debit", "money"),
                    Col("closing_credit", "رصيد دائن", "Closing credit", "money"),
                ],
                rows,
                {"debit": td, "credit": tc, "closing_debit": cd, "closing_credit": cc},
            )
        ],
        summary=[
            Item("مجموع المدين", "Total debit", td),
            Item("مجموع الدائن", "Total credit", tc),
            Item("الفرق", "Difference", td - tc),
        ],
    )


# ---------------------------------------------------------------- general ledger
@report(
    key="general_ledger",
    ar="دفتر الأستاذ",
    en="General ledger",
    group="accounting",
    perms=PERMS,
    filters=("date_range", "account_required"),
    description_ar="كل قيود حساب واحد مع الرصيد بعد كل قيد.",
    description_en="Every entry on one account, with the balance after each.",
)
def general_ledger(db: Session, f: Filters) -> Report:
    _ready(db)
    a = db.get(Account, f.account_id) if f.account_id else None
    if a is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "account_required"}
        )
    opening = ZERO
    if f.date_from:
        d, c = acc.balances(db, upto=f.date_from - timedelta(days=1)).get(a.id, (ZERO, ZERO))
        opening = acc.signed(a.type, d, c)
    stmt = (
        select(JournalEntry, JournalLine)
        .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
        .where(JournalLine.account_id == a.id)
        .order_by(JournalEntry.entry_date, JournalEntry.id, JournalLine.id)
    )
    if f.date_from:
        stmt = stmt.where(JournalEntry.entry_date >= f.date_from)
    if f.date_to:
        stmt = stmt.where(JournalEntry.entry_date <= f.date_to)
    bal = opening
    rows = [
        {
            "date": f.date_from,
            "entry_no": "",
            "description": "رصيد أول المدة",
            "memo": "",
            "debit": None,
            "credit": None,
            "balance": opening,
        }
    ]
    td = tc = ZERO
    for e, ln in db.execute(stmt):
        bal += acc.signed(a.type, ln.debit, ln.credit)
        td, tc = td + ln.debit, tc + ln.credit
        rows.append(
            {
                "date": e.entry_date,
                "entry_no": e.entry_no,
                "description": e.description,
                "memo": ln.memo,
                "debit": ln.debit or None,
                "credit": ln.credit or None,
                "balance": bal,
            }
        )
    return Report(
        sections=[
            Section(
                "entries",
                f"{a.code} {a.name_ar}",
                f"{a.code} {a.name_en or a.name_ar}",
                [
                    Col("date", "التاريخ", "Date", "date"),
                    Col("entry_no", "رقم القيد", "Entry"),
                    Col("description", "البيان", "Description"),
                    Col("memo", "ملاحظة", "Memo"),
                    Col("debit", "مدين", "Debit", "money"),
                    Col("credit", "دائن", "Credit", "money"),
                    Col("balance", "الرصيد", "Balance", "money"),
                ],
                rows,
                {"debit": td, "credit": tc, "balance": bal},
            )
        ],
        summary=[
            Item("رصيد أول المدة", "Opening balance", opening),
            Item("مجموع المدين", "Total debit", td),
            Item("مجموع الدائن", "Total credit", tc),
            Item("رصيد آخر المدة", "Closing balance", bal),
        ],
    )


# ---------------------------------------------------------------- income statement
@report(
    key="income_statement",
    ar="قائمة الدخل (الأرباح والخسائر)",
    en="Income statement (profit and loss)",
    group="accounting",
    perms=PERMS,
    filters=("date_range",),
    description_ar="الإيرادات والمصروفات وصافي الربح للفترة.",
    description_en="Revenue, expenses and net profit for the period.",
)
def income_statement(db: Session, f: Filters) -> Report:
    accounts = _ready(db)
    period = acc.balances(db, upto=f.date_to or _today(db), since=f.date_from)
    cols = [
        Col("code", "رقم الحساب", "Code"),
        Col("account", "الحساب", "Account"),
        Col("amount", "المبلغ", "Amount", "money"),
    ]
    sections, totals_by = [], {}
    for t in ("revenue", "expense"):
        rows = []
        for a in accounts:
            if a.type != t or a.id not in period:
                continue
            amount = acc.signed(t, *period[a.id])
            if amount:
                rows.append(
                    {
                        "code": a.code,
                        "account": a.name_ar,
                        "account_en": a.name_en,
                        "amount": amount,
                    }
                )
        totals_by[t] = sum((r["amount"] for r in rows), ZERO)
        sections.append(Section(t, TYPE_AR[t], TYPE_EN[t], cols, rows, {"amount": totals_by[t]}))
    profit = totals_by["revenue"] - totals_by["expense"]
    return Report(
        sections=sections,
        summary=[
            Item("مجموع الإيرادات", "Total revenue", totals_by["revenue"]),
            Item("مجموع المصروفات", "Total expenses", totals_by["expense"]),
            Item("صافي الربح (الخسارة)", "Net profit (loss)", profit),
        ],
        notes_ar=["الإيرادات بدون ضريبة القيمة المضافة."],
        notes_en=["Revenue is without VAT."],
    )


# ---------------------------------------------------------------- balance sheet
@report(
    key="balance_sheet",
    ar="الميزانية العمومية (قائمة المركز المالي)",
    en="Balance sheet",
    group="accounting",
    perms=PERMS,
    filters=("date_range",),
    description_ar="الأصول والالتزامات وحقوق الملكية في نهاية الفترة.",
    description_en="Assets, liabilities and equity at the end of the period.",
)
def balance_sheet(db: Session, f: Filters) -> Report:
    accounts = _ready(db)
    at = f.date_to or _today(db)
    total = acc.balances(db, upto=at)
    cols = [
        Col("code", "رقم الحساب", "Code"),
        Col("account", "الحساب", "Account"),
        Col("amount", "الرصيد", "Balance", "money"),
    ]
    sums: dict[str, Decimal] = defaultdict(lambda: ZERO)
    rows: dict[str, list] = defaultdict(list)
    for a in accounts:
        if a.id not in total:
            continue
        amount = acc.signed(a.type, *total[a.id])
        sums[a.type] += amount
        if a.type in ("asset", "liability", "equity") and amount:
            rows[a.type].append(
                {"code": a.code, "account": a.name_ar, "account_en": a.name_en, "amount": amount}
            )
    profit = sums["revenue"] - sums["expense"]
    rows["equity"].append(
        {
            "code": "",
            "account": "أرباح (خسائر) لم تُقفل بعد",
            "account_en": "Profit (loss) not yet closed",
            "amount": profit,
        }
    )
    equity = sums["equity"] + profit
    return Report(
        sections=[
            Section(
                "asset",
                TYPE_AR["asset"],
                TYPE_EN["asset"],
                cols,
                rows["asset"],
                {"amount": sums["asset"]},
            ),
            Section(
                "liability",
                TYPE_AR["liability"],
                TYPE_EN["liability"],
                cols,
                rows["liability"],
                {"amount": sums["liability"]},
            ),
            Section(
                "equity",
                TYPE_AR["equity"],
                TYPE_EN["equity"],
                cols,
                rows["equity"],
                {"amount": equity},
            ),
        ],
        summary=[
            Item("مجموع الأصول", "Total assets", sums["asset"]),
            Item("الالتزامات وحقوق الملكية", "Liabilities and equity", sums["liability"] + equity),
            Item("الفرق", "Difference", sums["asset"] - sums["liability"] - equity),
        ],
        notes_ar=[f"كما في {at:%d/%m/%Y}."],
        notes_en=[f"As at {at:%d/%m/%Y}."],
    )


# ---------------------------------------------------------------- VAT return
@report(
    key="vat_return",
    ar="إقرار ضريبة القيمة المضافة",
    en="VAT return",
    group="accounting",
    perms=PERMS,
    filters=("date_range",),
    description_ar="المبيعات والمشتريات حسب نوع الضريبة للفترة، لتعبئة الإقرار في بوابة الهيئة.",
    description_en="Sales and purchases by VAT type for the period, to fill in the return on ZATCA's portal.",
)
def vat_return(db: Session, f: Filters) -> Report:
    _ready(db)

    # Sales by the invoice line's VAT: standard (15%), zero-rated (healthcare for Saudi citizens),
    # and lines on services set as not subject to VAT.
    def kind(rate: Decimal, saudi: bool) -> str:
        return "standard" if rate > 0 else ("zero" if saudi else "none")

    sales = {
        k: [ZERO, ZERO, ZERO, ZERO] for k in ("standard", "zero", "none")
    }  # net, vat, adj net, adj vat
    for rate, saudi, net, vat in db.execute(
        select(
            InvoiceLine.vat_rate,
            Invoice.saudi,
            func.sum(InvoiceLine.net),
            func.sum(InvoiceLine.vat_amount),
        )
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(*within(Invoice.issued_at, f))
        .group_by(InvoiceLine.vat_rate, Invoice.saudi)
    ):
        s = sales[kind(rate, saudi)]
        s[0] += net or ZERO
        s[1] += vat or ZERO
    for rate, saudi, net, vat in db.execute(
        select(
            InvoiceLine.vat_rate,
            Invoice.saudi,
            func.sum(CreditNoteLine.net),
            func.sum(CreditNoteLine.vat),
        )
        .join(InvoiceLine, InvoiceLine.id == CreditNoteLine.invoice_line_id)
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .join(CreditNote, CreditNote.id == CreditNoteLine.credit_note_id)
        .where(*within(CreditNote.issued_at, f))
        .group_by(InvoiceLine.vat_rate, Invoice.saudi)
    ):
        s = sales[kind(rate, saudi)]
        s[2] += net or ZERO
        s[3] += vat or ZERO
    exp = select(Expense).where(Expense.cancelled_at.is_(None))
    if f.date_from:
        exp = exp.where(Expense.expense_date >= f.date_from)
    if f.date_to:
        exp = exp.where(Expense.expense_date <= f.date_to)
    expenses = list(db.scalars(exp))
    p_std = [
        sum((x.net for x in expenses if x.vat > 0), ZERO),
        sum((x.vat for x in expenses), ZERO),
    ]
    p_zero = sum((x.net for x in expenses if x.vat == 0), ZERO)
    cols = [
        Col("item", "البند", "Item"),
        Col("amount", "المبلغ (بدون الضريبة)", "Amount (without VAT)", "money"),
        Col("adjustment", "التعديلات (إشعارات دائنة)", "Adjustments (credit notes)", "money"),
        Col("vat", "مبلغ الضريبة", "VAT amount", "money"),
    ]
    labels = {
        "standard": ("المبيعات الخاضعة للنسبة الأساسية (15%)", "Standard rated sales (15%)"),
        "zero": (
            "المبيعات الخاضعة للنسبة الصفرية (الخدمات الصحية للمواطنين)",
            "Zero rated sales (healthcare for Saudi citizens)",
        ),
        "none": (
            "مبيعات خدمات غير خاضعة للضريبة في النظام (راجعها مع المحاسب)",
            "Sales of services set as not taxable (check with the accountant)",
        ),
    }
    sale_rows = [
        {
            "item": labels[k][0],
            "item_en": labels[k][1],
            "amount": v[0],
            "adjustment": -v[2] if v[2] else ZERO,
            "vat": v[1] - v[3],
        }
        for k, v in sales.items()
    ]
    output_vat = sum((r["vat"] for r in sale_rows), ZERO)
    buy_rows = [
        {
            "item": "المشتريات الخاضعة للنسبة الأساسية",
            "item_en": "Standard rated purchases",
            "amount": p_std[0],
            "adjustment": ZERO,
            "vat": p_std[1],
        },
        {
            "item": "مشتريات بدون ضريبة",
            "item_en": "Purchases without VAT",
            "amount": p_zero,
            "adjustment": ZERO,
            "vat": ZERO,
        },
    ]
    return Report(
        sections=[
            Section(
                "sales",
                "المبيعات",
                "Sales",
                cols,
                sale_rows,
                {"amount": sum((r["amount"] for r in sale_rows), ZERO), "vat": output_vat},
            ),
            Section(
                "purchases",
                "المشتريات",
                "Purchases",
                cols,
                buy_rows,
                {"amount": p_std[0] + p_zero, "vat": p_std[1]},
            ),
        ],
        summary=[
            Item("ضريبة المبيعات", "Output VAT", output_vat),
            Item("ضريبة المشتريات القابلة للخصم", "Input VAT to deduct", p_std[1]),
            Item("صافي الضريبة المستحقة", "Net VAT due", output_vat - p_std[1]),
        ],
        notes_ar=[
            "المبيعات حسب تاريخ إصدار الفاتورة، والمشتريات حسب تاريخ المصروف. ضريبة المشتريات تُخصم فقط بفاتورة ضريبية من المورد.",
            "بعد تقديم الإقرار: سجّل السداد بتحويل من الحساب البنكي إلى «ضريبة القيمة المضافة المستحقة للهيئة»، وأقفل الفترة.",
        ],
        notes_en=[
            "Sales by invoice date, purchases by expense date. Input VAT is deducted only with the supplier's tax invoice.",
            "After filing: record the payment as a transfer from the bank to 'VAT due to ZATCA', and lock the period.",
        ],
    )


# ---------------------------------------------------------------- expenses
@report(
    key="expenses",
    ar="تقرير المصروفات",
    en="Expenses report",
    group="accounting",
    perms=PERMS,
    filters=("date_range",),
    description_ar="المصروفات بالتفصيل والمجموع لكل بند.",
    description_en="Expenses in detail, with a total per category.",
)
def expenses_report(db: Session, f: Filters) -> Report:
    accounts = {a.id: a for a in _ready(db)}
    stmt = (
        select(Expense)
        .where(Expense.cancelled_at.is_(None))
        .order_by(Expense.expense_date, Expense.id)
    )
    if f.date_from:
        stmt = stmt.where(Expense.expense_date >= f.date_from)
    if f.date_to:
        stmt = stmt.where(Expense.expense_date <= f.date_to)
    rows, by = [], defaultdict(lambda: [ZERO, ZERO, ZERO])
    for x in db.scalars(stmt):
        a = accounts[x.account_id]
        rows.append(
            {
                "date": x.expense_date,
                "category": a.name_ar,
                "category_en": a.name_en,
                "supplier": x.supplier_name,
                "vat_no": x.supplier_vat_no,
                "invoice_no": x.supplier_invoice_no,
                "description": x.description,
                "net": x.net,
                "vat": x.vat,
                "total": x.total,
            }
        )
        s = by[a.id]
        s[0], s[1], s[2] = s[0] + x.net, s[1] + x.vat, s[2] + x.total
    money = ("net", "vat", "total")
    tot = {k: sum((r[k] for r in rows), ZERO) for k in money}
    cat_rows = [
        {
            "category": accounts[i].name_ar,
            "category_en": accounts[i].name_en,
            "net": v[0],
            "vat": v[1],
            "total": v[2],
        }
        for i, v in sorted(by.items(), key=lambda kv: accounts[kv[0]].code)
    ]
    return Report(
        sections=[
            Section(
                "by_category",
                "حسب البند",
                "By category",
                [
                    Col("category", "البند", "Category"),
                    Col("net", "المبلغ", "Amount", "money"),
                    Col("vat", "الضريبة", "VAT", "money"),
                    Col("total", "الإجمالي", "Total", "money"),
                ],
                cat_rows,
                tot,
            ),
            Section(
                "detail",
                "التفاصيل",
                "Detail",
                [
                    Col("date", "التاريخ", "Date", "date"),
                    Col("category", "البند", "Category"),
                    Col("supplier", "المورد", "Supplier"),
                    Col("vat_no", "الرقم الضريبي", "VAT no."),
                    Col("invoice_no", "رقم فاتورة المورد", "Supplier invoice"),
                    Col("description", "الوصف", "Description"),
                    Col("net", "المبلغ", "Amount", "money"),
                    Col("vat", "الضريبة", "VAT", "money"),
                    Col("total", "الإجمالي", "Total", "money"),
                ],
                rows,
                tot,
            ),
        ],
        summary=[
            Item("مجموع المصروفات", "Total expenses", tot["total"]),
            Item("ضريبة المشتريات", "Input VAT", tot["vat"]),
        ],
    )
