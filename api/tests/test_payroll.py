# ruff: noqa: F811  (the `setup` fixture is shared with test_billing_docs)
"""M13b payroll: salary plus commission with the three materials options (owner, 2026-12-02),
GOSI, end of service, approval to the books, paying, Mudad file."""

import calendar
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models import DoctorCommissionRule, DraftLine
from tests.conftest import login
from tests.test_billing_docs import line, setup  # noqa: F401
from tests.test_ledger import cash, collect, send_po
from tests.test_reports import TODAY, run, summary

MONTH = {"year": TODAY.year, "month": TODAY.month}
FIRST = TODAY.replace(day=1)


def doctor_bill(client, setup, db, paid: str):
    """The owner's example: a 1,000-riyal-ish treatment with materials, the doctor at 30%."""
    setup["veneer"].cost_price = Decimal(200)  # materials of one veneer
    db.add(DoctorCommissionRule(doctor_id=setup["doc"].id, percent=Decimal(30)))
    db.commit()
    po = send_po(client, setup["resident"], [line(setup["veneer"])], doctor_id=setup["doc"].id)
    collect(client, po, [cash(paid)])  # 1200 + 15% VAT = 1380
    return po


def employee(client, **kw):
    body = {
        "name_ar": "د. ريم",
        "nationality": "GB",
        "national_id": "2123456789",
        "join_date": str(FIRST),
        "monthly_salary": "10000",
        "gosi_scheme": "new",
        "iban": "SA0380000000608010167519",
        "bank_name": "الراجحي",
        **kw,
    }
    r = client.post("/payroll/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_three_materials_options(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    po = doctor_bill(client, setup, db, "1380")
    login(client, "acc")
    e = employee(client, doctor_id=setup["doc"].id)

    def commission(mode: str) -> dict:
        cur = client.get("/payroll/employees").json()[0]
        upd = client.put(
            f"/payroll/employees/{e['id']}",
            json={
                **{
                    k: cur[k]
                    for k in (
                        "name_ar",
                        "nationality",
                        "national_id",
                        "join_date",
                        "monthly_salary",
                        "iban",
                        "bank_name",
                        "gosi_scheme",
                        "doctor_id",
                    )
                },
                "commission_materials": mode,
                "version": cur["version"],
            },
        )
        assert upd.status_code == 200, upd.text
        return client.get("/payroll/commission", params={"employee_id": e["id"], **MONTH}).json()

    c = commission("clinic")
    assert (c["collected"], c["materials"], c["commission"]) == ("1200.00", "200.00", "360.00")
    assert commission("shared")["commission"] == "300.00"  # 30% x (1200 - 200)
    assert commission("doctor")["commission"] == "160.00"  # 30% x 1200 - 200
    # The real lab bill for this crown was 500: entered on the bill line.
    dl = db.scalar(
        select(DraftLine).where(
            DraftLine.parent_type == "payment_order", DraftLine.parent_id == po["id"]
        )
    )
    assert (
        client.put(f"/payroll/material-cost/{dl.id}", json={"material_cost": "500"}).status_code
        == 204
    )
    c = client.get("/payroll/commission", params={"employee_id": e["id"], **MONTH}).json()
    assert c["commission"] == "-140.00" and c["rows"][0]["material_overridden"] is True
    # A negative month is not taken from the salary: it carries to the next month.
    r = client.post("/payroll/runs", json=MONTH).json()
    ln = r["lines"][0]
    assert (ln["commission"], ln["carry_out"], ln["salary"]) == ("0.00", "-140.00", "10000.00")
    assert ln["gosi_employee"] == "0.00" and ln["gosi_employer"] == "200.00"  # non-Saudi: 2%
    assert client.post(f"/payroll/runs/{r['id']}/approve").json()["status"] == "approved"
    nxt = {"year": TODAY.year + (TODAY.month == 12), "month": TODAY.month % 12 + 1}
    r2 = client.post("/payroll/runs", json=nxt).json()
    assert r2["lines"][0]["carry_in"] == "-140.00" and r2["lines"][0]["commission"] == "0.00"
    # Reopening the first month is refused while a later month is approved.
    client.post(f"/payroll/runs/{r2['id']}/approve")
    assert (
        client.post(f"/payroll/runs/{r['id']}/reopen", json={"reason": "خطأ"}).json()["detail"][
            "code"
        ]
        == "later_month_approved"
    )


def test_part_payment_counts_materials_in_proportion(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    doctor_bill(client, setup, db, "690")  # half the bill
    login(client, "acc")
    e = employee(client, doctor_id=setup["doc"].id, commission_materials="doctor")
    c = client.get("/payroll/commission", params={"employee_id": e["id"], **MONTH}).json()
    assert (c["collected"], c["materials"], c["commission"]) == ("600.00", "100.00", "80.00")


def test_month_to_the_books_paid_and_mudad(client, setup, db, make_user):
    make_user("acc", ["cashier"])
    login(client, "acc")
    e = employee(
        client, name_ar="نورة", nationality="SA", national_id="1012345678", monthly_salary="6000"
    )
    r = client.post("/payroll/runs", json=MONTH).json()
    ln = r["lines"][0]
    assert ln["gosi_employee"] == "645.00" and ln["gosi_employer"] == "765.00"  # 10.75% / 12.75%
    assert Decimal(ln["eosb_accrual"]) > 0 and ln["net_pay"] == "5355.00"
    # A deduction needs a note; it lowers the net pay.
    bad = client.put(f"/payroll/runs/{r['id']}/lines/{ln['id']}", json={"adjustment": "-200"})
    assert bad.json()["detail"]["code"] == "adjustment_note_required"
    r = client.put(
        f"/payroll/runs/{r['id']}/lines/{ln['id']}",
        json={"adjustment": "-200", "adjustment_note": "غياب يوم"},
    ).json()
    assert r["lines"][0]["net_pay"] == "5155.00"
    r = client.post(f"/payroll/runs/{r['id']}/approve").json()
    assert r["status"] == "approved" and r["entry_id"]
    accounts = {a["system_key"]: a for a in client.get("/accounting/accounts").json()}
    assert accounts["salaries_payable"]["balance"] == "5155.00"
    assert accounts["gosi_payable"]["balance"] == "1410.00"
    assert accounts["salaries_exp"]["balance"] == "5800.00"
    assert accounts["eosb_provision"]["balance"] == ln["eosb_accrual"]
    assert summary(run(client, "trial_balance"))["Difference"] == "0.00"
    # Back to draft and approved again (e.g. a forgotten bonus), then paid from the bank.
    r = client.post(f"/payroll/runs/{r['id']}/reopen", json={"reason": "مكافأة"}).json()
    assert r["status"] == "draft"
    accounts = {a["system_key"]: a for a in client.get("/accounting/accounts").json()}
    assert accounts["salaries_payable"]["balance"] == "0.00"
    client.post(f"/payroll/runs/{r['id']}/approve")
    r = client.post(f"/payroll/runs/{r['id']}/pay", json={"paid_on": str(TODAY)}).json()
    assert r["status"] == "paid"
    accounts = {a["system_key"]: a for a in client.get("/accounting/accounts").json()}
    assert (
        accounts["salaries_payable"]["balance"] == "0.00"
        and accounts["bank"]["balance"] == "-5155.00"
    )
    assert (
        client.post(f"/payroll/runs/{r['id']}/reopen", json={"reason": "x" * 5}).status_code == 422
    )
    csv = client.get(f"/payroll/runs/{r['id']}/mudad")
    assert csv.status_code == 200 and "attachment" in csv.headers["content-disposition"]
    text = csv.content.decode("utf-8-sig")
    assert "Net Salary" in text and "1012345678" in text and "5155.00" in text
    assert client.post("/payroll/runs", json=MONTH).status_code == 409  # one run a month
    assert e["eosb_today"] != "0.00"


def test_joining_late_in_the_month_prorates_gosi_too(client, setup, db, make_user):
    """Someone who joins two days before the month ends pays two days' GOSI, not a whole
    month's, so their net pay can't go below zero (found by the e2e test on 30 December)."""
    make_user("acc", ["cashier"])
    login(client, "acc")
    prev = FIRST - timedelta(days=1)
    days_in_month = calendar.monthrange(prev.year, prev.month)[1]
    joined = date(prev.year, prev.month, days_in_month - 1)
    employee(
        client,
        name_ar="سارة",
        nationality="SA",
        national_id="1098765432",
        monthly_salary="15000",
        join_date=str(joined),
    )
    r = client.post("/payroll/runs", json={"year": prev.year, "month": prev.month}).json()
    ln = r["lines"][0]
    salary = Decimal(ln["salary"])
    assert salary == (Decimal(15000) * 2 / days_in_month).quantize(Decimal("0.01"))
    assert Decimal(ln["gosi_employee"]) == (salary * Decimal("0.1075")).quantize(Decimal("0.01"))
    assert Decimal(ln["net_pay"]) > 0
    assert client.post(f"/payroll/runs/{r['id']}/approve").json()["status"] == "approved"


def test_payroll_permissions_and_checks(client, setup, make_user):
    make_user("acc", ["cashier"])
    login(client, "amal")
    assert client.get("/payroll/employees").status_code == 403
    login(client, "acc")
    bad = client.post(
        "/payroll/employees",
        json={"name_ar": "x", "join_date": str(TODAY), "monthly_salary": "1", "iban": "SA12"},
    )
    assert bad.status_code == 422
    employee(client, doctor_id=setup["doc"].id)
    dup = client.post(
        "/payroll/employees",
        json={
            "name_ar": "y",
            "join_date": str(TODAY),
            "monthly_salary": "1",
            "doctor_id": setup["doc"].id,
        },
    )
    assert dup.json()["detail"]["code"] == "doctor_has_employee"
