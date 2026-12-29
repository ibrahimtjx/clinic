# ruff: noqa: F811  (the `setup` fixture is shared with test_billing_docs)
"""M13 accounting: documents post themselves to the books, expenses, transfers, manual entries,
lock date, reports and who may see them (owner, 2026-12-02)."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models import Account, JournalEntry
from tests.conftest import login
from tests.test_billing_docs import line, setup  # noqa: F401
from tests.test_ledger import cash, collect, send_po
from tests.test_reports import RANGE, TODAY, run, summary


def ids(db) -> dict[str, int]:
    return dict(db.execute(select(Account.system_key, Account.id)).all())


def code(db, c: str) -> int:
    return db.scalar(select(Account.id).where(Account.code == c))


def test_documents_post_to_the_books(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    resident, saudi = setup["resident"], setup["saudi"]
    po = send_po(client, resident, [line(setup["veneer"])])  # 1200 + 180 VAT, not insured
    inv = collect(client, po, [cash("1000"), cash("380", "mada")]).json()["invoice"]
    client.post(f"/patients/{saudi.id}/deposits", json={"payments": [cash("100")]})
    login(client, "acc")
    o = client.get("/accounting/overview").json()
    assert (o["cash"], o["card"], o["bank"]) == ("1100.00", "380.00", "0.00")
    assert (o["patient_ar"], o["patient_deposits"], o["vat_payable"]) == (
        "0.00",
        "100.00",
        "180.00",
    )
    assert (o["month_revenue"], o["month_profit"]) == ("1200.00", "1200.00")
    # Each document once: looking again posts nothing new.
    n = db.scalar(select(text("count(*)")).select_from(JournalEntry))
    client.get("/accounting/overview")
    assert db.scalar(select(text("count(*)")).select_from(JournalEntry)) == n == 3
    # The whole invoice credited, the money kept on the patient's account.
    cn = client.post(
        f"/invoices/{inv['id']}/credit-notes",
        json={"reason": "خطأ", "refund": {"to_deposit": True}},
    )
    assert cn.status_code == 201, cn.text
    o = client.get("/accounting/overview").json()
    assert (o["month_revenue"], o["vat_payable"], o["patient_ar"]) == ("0.00", "0.00", "0.00")
    assert o["patient_deposits"] == "1480.00" and o["cash"] == "1100.00"
    entries = client.get("/accounting/entries").json()
    assert {e["source"] for e in entries} == {"invoice", "receipt", "credit_note"}
    one = client.get(f"/accounting/entries/{entries[0]['id']}").json()
    assert sum(float(x["debit"]) for x in one["lines"]) == sum(
        float(x["credit"]) for x in one["lines"]
    )
    tb = summary(run(client, "trial_balance"))
    assert tb["Difference"] == "0.00" and tb["Total debit"] == tb["Total credit"]
    bs = summary(run(client, "balance_sheet"))
    assert bs["Difference"] == "0.00" and bs["Total assets"] == "1480.00"


def test_insured_invoice_splits_receivables(client, setup, make_user):
    make_user("acc", ["cashier"])
    po = send_po(client, setup["resident"], [line(setup["cons"]), line(setup["xray"])])
    collect(client, po, [cash(po["patient_share"])])  # patient 126.50, the insurer the rest
    login(client, "acc")
    accounts = {a["system_key"]: a for a in client.get("/accounting/accounts").json()}
    assert accounts["patient_ar"]["balance"] == "0.00"
    assert (
        accounts["insurance_ar"]["balance"] == f"{402.50 - 126.50:.2f}"
    )  # (200+150)*1.15 - 126.50
    assert accounts["revenue"]["balance"] == "350.00"


def test_expenses_with_vat_and_cancel(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    login(client, "acc")
    a = ids(db)
    rent = code(db, "5200")
    body = {
        "expense_date": str(TODAY),
        "account_id": rent,
        "net": "5000",
        "vat": "750",
        "supplier_name": "مكتب العقار",
    }
    # Input VAT needs the supplier's VAT number (a tax invoice).
    assert (
        client.post("/accounting/expenses", json=body).json()["detail"]["code"]
        == "supplier_vat_required"
    )
    body["supplier_vat_no"] = "300000000000003"
    x = client.post("/accounting/expenses", json=body)
    assert x.status_code == 201, x.text
    x = x.json()
    assert (
        x["total"] == "5750.00"
        and x["paid_from_id"] == a["bank"]
        and x["entry_no"].startswith("JE-")
    )
    # Paying from the patient deposits account is not allowed.
    bad = client.post("/accounting/expenses", json={**body, "paid_from_id": a["patient_deposits"]})
    assert bad.json()["detail"]["code"] == "not_payment_account"
    vat = summary(run(client, "vat_return"))
    assert vat["Input VAT to deduct"] == "750.00" and vat["Net VAT due"] == "-750.00"
    accounts = {acct["id"]: acct for acct in client.get("/accounting/accounts").json()}
    assert accounts[a["bank"]]["balance"] == "-5750.00" and accounts[rent]["balance"] == "5000.00"
    c = client.post(f"/accounting/expenses/{x['id']}/cancel", json={"reason": "مكرر"}).json()
    assert c["cancelled_at"]
    accounts = {acct["id"]: acct for acct in client.get("/accounting/accounts").json()}
    assert accounts[a["bank"]]["balance"] == "0.00" and accounts[rent]["balance"] == "0.00"
    assert (
        client.post(f"/accounting/expenses/{x['id']}/cancel", json={"reason": "مكرر"}).status_code
        == 409
    )
    rep = run(client, "expenses")
    assert summary(rep)["Total expenses"] == "0.00"  # cancelled expenses are left out


def test_vat_return_splits_standard_and_zero_rated_sales(client, setup, make_user):
    make_user("acc", ["cashier"])
    po = send_po(client, setup["resident"], [line(setup["veneer"])])  # 1200 at 15%
    collect(client, po, [cash("1380")])
    po2 = send_po(client, setup["saudi"], [line(setup["veneer"])])  # Saudi citizen: 0%
    collect(client, po2, [cash(po2["patient_share"])])
    login(client, "acc")
    rep = run(client, "vat_return")
    sales = {r["item_en"]: r for r in rep["sections"][0]["rows"]}
    assert sales["Standard rated sales (15%)"]["amount"] == "1200.00"
    assert sales["Standard rated sales (15%)"]["vat"] == "180.00"
    assert sales["Zero rated sales (healthcare for Saudi citizens)"]["amount"] == "1200.00"
    assert summary(rep)["Output VAT"] == "180.00"


def test_manual_entries_transfers_reversal_and_lock(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    login(client, "acc")
    a = ids(db)
    unbalanced = {
        "entry_date": str(TODAY),
        "description": "رأس المال",
        "lines": [
            {"account_id": a["bank"], "debit": "100000"},
            {"account_id": a["capital"], "credit": "90000"},
        ],
    }
    r = client.post("/accounting/entries", json=unbalanced)
    assert r.json()["detail"]["code"] == "entry_not_balanced"
    ok = {
        **unbalanced,
        "opening": True,
        "lines": [
            {"account_id": a["bank"], "debit": "100000"},
            {"account_id": a["capital"], "credit": "100000"},
        ],
    }
    e = client.post("/accounting/entries", json=ok)
    assert e.status_code == 201, e.text
    e = e.json()
    assert e["source"] == "opening"
    t = client.post(
        "/accounting/transfers",
        json={
            "entry_date": str(TODAY),
            "from_account_id": a["bank"],
            "to_account_id": a["cash"],
            "amount": "500",
        },
    ).json()
    assert [(x["account_id"], x["debit"], x["credit"]) for x in t["lines"]] == [
        (a["cash"], "500.00", "0.00"),
        (a["bank"], "0.00", "500.00"),
    ]
    rev = client.post(f"/accounting/entries/{t['id']}/reverse", json={"reason": "خطأ في المبلغ"})
    assert rev.status_code == 201 and rev.json()["reverses_id"] == t["id"]
    assert (
        client.post(
            f"/accounting/entries/{t['id']}/reverse", json={"reason": "مرة أخرى"}
        ).status_code
        == 409
    )
    got = client.get(f"/accounting/entries/{t['id']}").json()
    assert got["reversed_by_no"] == rev.json()["entry_no"]
    # Lock the books up to today: nothing more can be entered for today.
    assert client.put("/accounting/settings", json={"lock_date": str(TODAY)}).json()[
        "lock_date"
    ] == str(TODAY)
    locked = client.post("/accounting/entries", json=ok)
    assert locked.json()["detail"] == {"code": "period_locked", "lock_date": str(TODAY)}
    # Invoice entries are corrected with credit notes, not reversed by hand.
    po = send_po(client, setup["resident"], [line(setup["xray"])])
    collect(client, po, [cash(po["patient_share"])])
    login(client, "acc")
    inv_entry = next(
        x for x in client.get("/accounting/entries").json() if x["source"] == "invoice"
    )
    r = client.post(f"/accounting/entries/{inv_entry['id']}/reverse", json={"reason": "تجربة"})
    assert r.json()["detail"]["code"] == "posted_from_document"


def test_journal_is_append_only(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    login(client, "acc")
    a = ids(db)
    client.post(
        "/accounting/transfers",
        json={
            "entry_date": str(TODAY),
            "from_account_id": a["bank"],
            "to_account_id": a["cash"],
            "amount": "50",
        },
    )
    db.commit()
    for sql in ("UPDATE journal_lines SET debit = debit + 1", "DELETE FROM journal_entries"):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(sql))


def test_accounts_and_permissions(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    make_user("boss", ["manager"])
    login(client, "amal")  # reception
    assert client.get("/accounting/overview").status_code == 403
    assert "trial_balance" not in {r["key"] for r in client.get("/reports").json()}
    login(client, "boss")
    assert client.get("/accounting/overview").status_code == 200
    keys = {r["key"] for r in client.get("/reports").json()}
    assert {
        "trial_balance",
        "general_ledger",
        "income_statement",
        "balance_sheet",
        "vat_return",
        "expenses",
    } <= keys
    login(client, "acc")
    new = client.post(
        "/accounting/accounts",
        json={
            "code": "5310",
            "name_ar": "اشتراكات البرامج",
            "type": "expense",
            "is_expense_category": True,
        },
    )
    assert new.status_code == 201
    assert (
        client.post(
            "/accounting/accounts", json={"code": "5310", "name_ar": "x", "type": "expense"}
        ).status_code
        == 409
    )
    cash_acct = next(
        x for x in client.get("/accounting/accounts").json() if x["system_key"] == "cash"
    )
    off = client.put(
        f"/accounting/accounts/{cash_acct['id']}",
        json={"version": cash_acct["version"], "name_ar": cash_acct["name_ar"], "is_active": False},
    )
    assert off.json()["detail"]["code"] == "system_account"
    gl = run(client, "general_ledger", account_id=cash_acct["id"])
    assert gl["sections"][0]["rows"][0]["description"] == "رصيد أول المدة"
    assert client.get("/reports/general_ledger", params=RANGE).status_code == 422
