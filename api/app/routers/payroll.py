"""Payroll screens (M13b): employees, monthly runs, doctors' commission detail, Mudad file.

Same access as accounting: admin, the manager and the accountant (owner, 2026-12-02: the manager
sees every salary, the doctors' too).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field, PlainSerializer
from sqlalchemy import select

from app.audit import log_event
from app.crud import not_found, updater_name
from app.deps import DbSession, Principal, check_version, require
from app.models import Doctor, DraftLine, Employee, PayrollLine, PayrollRun, Setting
from app.services import payroll as pr
from app.services.accounting import err

router = APIRouter(prefix="/payroll", tags=["payroll"])
View = Depends(require("accounting.view"))
Edit = Depends(require("accounting.edit"))
Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]
AmountIn = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


# ---------------------------------------------------------------- employees
class EmployeeIn(BaseModel):
    name_ar: str = Field(min_length=1, max_length=150)
    name_en: str = Field("", max_length=150)
    national_id: str = Field("", pattern=r"^(\d{10})?$")
    nationality: str = Field("", pattern=r"^([A-Z]{2})?$")
    job_title: str = Field("", max_length=100)
    doctor_id: int | None = None
    join_date: date
    end_date: date | None = None
    monthly_salary: AmountIn
    gosi_wage: AmountIn | None = None  # the total salary when left out
    gosi_scheme: Literal["old", "new", "none"] = "new"
    commission_materials: Literal["clinic", "shared", "doctor"] = "clinic"
    bank_name: str = Field("", max_length=100)
    iban: str = Field("", pattern=r"^(SA\d{22})?$")
    is_active: bool = True


class EmployeeUpdate(EmployeeIn):
    version: int


class EmployeeOut(BaseModel):
    id: int
    name_ar: str
    name_en: str
    national_id: str
    nationality: str
    job_title: str
    doctor_id: int | None
    doctor_name_ar: str | None = None
    join_date: date
    end_date: date | None
    monthly_salary: Money
    gosi_wage: Money
    gosi_scheme: str
    commission_materials: str
    bank_name: str
    iban: str
    is_active: bool
    version: int
    eosb_today: Money = Decimal(0)  # end-of-service award if the contract ended today


def _emp_out(db, e: Employee) -> EmployeeOut:
    from sqlalchemy import func

    today = db.scalar(select(func.current_date()))
    return EmployeeOut(
        **{
            k: getattr(e, k)
            for k in EmployeeOut.model_fields
            if hasattr(e, k) and k != "eosb_today"
        },
        doctor_name_ar=pr.doctor_name(db, e.doctor_id),
        eosb_today=pr.eosb_liability(e, min(today, e.end_date or today)),
    )


def _check_emp(db, body: EmployeeIn, eid: int | None = None) -> None:
    if body.end_date and body.end_date < body.join_date:
        raise err("end_before_join")
    if body.doctor_id is not None:
        if db.get(Doctor, body.doctor_id) is None:
            raise err("unknown_doctor")
        other = db.scalar(select(Employee.id).where(Employee.doctor_id == body.doctor_id))
        if other and other != eid:
            raise err("doctor_has_employee", status.HTTP_409_CONFLICT)


@router.get("/employees", response_model=list[EmployeeOut])
def list_employees(db: DbSession, _: Principal = View) -> list[EmployeeOut]:
    return [
        _emp_out(db, e)
        for e in db.scalars(select(Employee).order_by(Employee.is_active.desc(), Employee.name_ar))
    ]


@router.post("/employees", response_model=EmployeeOut, status_code=201)
def create_employee(body: EmployeeIn, db: DbSession, p: Principal = Edit) -> EmployeeOut:
    _check_emp(db, body)
    data = body.model_dump()
    data["gosi_wage"] = body.gosi_wage if body.gosi_wage is not None else body.monthly_salary
    e = Employee(**data, created_by=p.user.id, updated_by=p.user.id)
    db.add(e)
    db.commit()
    return _emp_out(db, e)


@router.put("/employees/{eid}", response_model=EmployeeOut)
def update_employee(
    eid: int, body: EmployeeUpdate, db: DbSession, p: Principal = Edit
) -> EmployeeOut:
    e = db.get(Employee, eid)
    if e is None:
        raise not_found()
    check_version(e.version, body.version, updater_name(db, e), e.updated_at)
    _check_emp(db, body, eid)
    data = body.model_dump(exclude={"version"})
    data["gosi_wage"] = body.gosi_wage if body.gosi_wage is not None else body.monthly_salary
    for k, v in data.items():
        setattr(e, k, v)
    e.updated_by = p.user.id
    db.commit()
    return _emp_out(db, e)


# ---------------------------------------------------------------- settings
@router.get("/settings", response_model=pr.PayrollSettings)
def get_settings(db: DbSession, _: Principal = View) -> pr.PayrollSettings:
    return pr.get_settings(db)


@router.put("/settings", response_model=pr.PayrollSettings)
def put_settings(
    body: pr.PayrollSettings, db: DbSession, p: Principal = Edit
) -> pr.PayrollSettings:
    row = db.get(Setting, pr.SETTINGS_KEY)
    value = body.model_dump(mode="json")
    if row is None:
        db.add(Setting(key=pr.SETTINGS_KEY, value_json=value, updated_by=p.user.id))
    else:
        row.value_json, row.updated_by = value, p.user.id
    db.commit()
    return pr.get_settings(db)


# ---------------------------------------------------------------- runs
class LineOut(BaseModel):
    id: int
    employee_id: int
    name_ar: str
    name_en: str
    doctor_id: int | None
    commission_materials: str
    salary: Money
    collected: Money
    materials: Money
    commission_calc: Money
    carry_in: Money
    commission: Money
    carry_out: Money
    adjustment: Money
    adjustment_note: str
    gosi_employee: Money
    gosi_employer: Money
    eosb_accrual: Money
    net_pay: Money


class RunOut(BaseModel):
    id: int
    year: int
    month: int
    status: str
    version: int
    approved_at: datetime | None
    paid_on: date | None
    entry_id: int | None
    paid_entry_id: int | None
    total_net: Money = Decimal(0)
    total_cost: Money = Decimal(0)  # what the month costs the clinic
    lines: list[LineOut] = []


def _run_out(db, run: PayrollRun, with_lines: bool = True) -> RunOut:
    rows = list(
        db.execute(
            select(PayrollLine, Employee)
            .join(Employee, Employee.id == PayrollLine.employee_id)
            .where(PayrollLine.run_id == run.id)
            .order_by(Employee.name_ar)
        )
    )
    lines = [
        LineOut(
            **{k: getattr(x, k) for k in LineOut.model_fields if hasattr(x, k)},
            name_ar=e.name_ar,
            name_en=e.name_en,
            doctor_id=e.doctor_id,
            commission_materials=e.commission_materials,
        )
        for x, e in rows
    ]
    return RunOut(
        id=run.id,
        year=run.year,
        month=run.month,
        status=run.status,
        version=run.version,
        approved_at=run.approved_at,
        paid_on=run.paid_on,
        entry_id=run.entry_id,
        paid_entry_id=run.paid_entry_id,
        total_net=sum((x.net_pay for x, _ in rows), Decimal(0)),
        total_cost=sum(
            (
                x.salary + x.commission + x.adjustment + x.gosi_employer + x.eosb_accrual
                for x, _ in rows
            ),
            Decimal(0),
        ),
        lines=lines if with_lines else [],
    )


def _run(db, rid: int) -> PayrollRun:
    run = db.get(PayrollRun, rid, with_for_update=True)
    if run is None:
        raise not_found()
    return run


@router.get("/runs", response_model=list[RunOut])
def list_runs(db: DbSession, _: Principal = View) -> list[RunOut]:
    runs = db.scalars(select(PayrollRun).order_by(PayrollRun.year.desc(), PayrollRun.month.desc()))
    return [_run_out(db, r, with_lines=False) for r in runs]


class RunIn(BaseModel):
    year: int = Field(ge=2020, le=2100)
    month: int = Field(ge=1, le=12)


@router.post("/runs", response_model=RunOut, status_code=201)
def create_run(body: RunIn, db: DbSession, p: Principal = Edit) -> RunOut:
    if db.scalar(
        select(PayrollRun.id).where(PayrollRun.year == body.year, PayrollRun.month == body.month)
    ):
        raise err("payroll_exists", status.HTTP_409_CONFLICT)
    run = PayrollRun(year=body.year, month=body.month, created_by=p.user.id, updated_by=p.user.id)
    db.add(run)
    db.flush()
    pr.build(db, run)
    db.commit()
    return _run_out(db, run)


@router.get("/runs/{rid}", response_model=RunOut)
def get_run(rid: int, db: DbSession, _: Principal = View) -> RunOut:
    run = db.get(PayrollRun, rid)
    if run is None:
        raise not_found()
    return _run_out(db, run)


@router.post("/runs/{rid}/recalculate", response_model=RunOut)
def recalculate(rid: int, db: DbSession, p: Principal = Edit) -> RunOut:
    run = _run(db, rid)
    pr.build(db, run)
    run.updated_by = p.user.id
    db.commit()
    return _run_out(db, run)


class AdjustIn(BaseModel):
    adjustment: Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
    adjustment_note: str = Field("", max_length=300)


@router.put("/runs/{rid}/lines/{lid}", response_model=RunOut)
def adjust(rid: int, lid: int, body: AdjustIn, db: DbSession, p: Principal = Edit) -> RunOut:
    """An addition (overtime, bonus) or a deduction (absence) on one employee's month."""
    run = _run(db, rid)
    if run.status != "draft":
        raise err("payroll_not_draft")
    x = db.get(PayrollLine, lid)
    if x is None or x.run_id != run.id:
        raise not_found()
    if body.adjustment and not body.adjustment_note.strip():
        raise err("adjustment_note_required")
    x.adjustment, x.adjustment_note = body.adjustment, body.adjustment_note.strip()
    x.net_pay = x.salary + x.commission + x.adjustment - x.gosi_employee
    if x.net_pay < 0:
        raise err("negative_net_pay")
    run.updated_by = p.user.id
    db.commit()
    return _run_out(db, run)


@router.post("/runs/{rid}/approve", response_model=RunOut)
def approve(rid: int, db: DbSession, p: Principal = Edit) -> RunOut:
    run = _run(db, rid)
    pr.approve(db, run, p.user.id)
    log_event(db, "approve", "payroll_runs", run.id, new={"month": f"{run.year}-{run.month:02d}"})
    db.commit()
    return _run_out(db, run)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/runs/{rid}/reopen", response_model=RunOut)
def reopen(rid: int, body: ReasonIn, db: DbSession, p: Principal = Edit) -> RunOut:
    run = _run(db, rid)
    pr.reopen(db, run, body.reason, p.user.id)
    log_event(db, "reopen", "payroll_runs", run.id, new={"reason": body.reason})
    db.commit()
    return _run_out(db, run)


class PayIn(BaseModel):
    paid_on: date


@router.post("/runs/{rid}/pay", response_model=RunOut)
def pay(rid: int, body: PayIn, db: DbSession, p: Principal = Edit) -> RunOut:
    run = _run(db, rid)
    pr.pay(db, run, body.paid_on, p.user.id)
    db.commit()
    return _run_out(db, run)


@router.delete("/runs/{rid}", status_code=204)
def delete_run(rid: int, db: DbSession, p: Principal = Edit) -> Response:
    run = _run(db, rid)
    if run.status != "draft":
        raise err("payroll_not_draft")
    db.delete(run)
    db.commit()
    return Response(status_code=204)


@router.get("/runs/{rid}/mudad")
def mudad(rid: int, db: DbSession, _: Principal = View) -> Response:
    run = db.get(PayrollRun, rid)
    if run is None:
        raise not_found()
    return Response(
        pr.mudad_csv(db, run),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="mudad-{run.year}-{run.month:02d}.csv"'
        },
    )


# ---------------------------------------------------------------- commission detail
class CommissionRowOut(BaseModel):
    when: datetime
    invoice_id: int
    invoice_no: str
    patient: str
    draft_line_id: int | None
    description: str
    collected: Money
    rate: Money
    materials: Money
    material_cost: Money
    material_overridden: bool


class CommissionOut(BaseModel):
    employee_id: int
    doctor_id: int
    mode: str
    collected: Money
    materials: Money
    commission: Money
    rows: list[CommissionRowOut]


@router.get("/commission", response_model=CommissionOut)
def commission(
    db: DbSession,
    _: Principal = View,
    employee_id: int = Query(...),
    year: int = Query(..., ge=2020, le=2100),
    month: int = Query(..., ge=1, le=12),
) -> CommissionOut:
    e = db.get(Employee, employee_id)
    if e is None or e.doctor_id is None:
        raise not_found()
    start, end = pr.month_range(year, month)
    rows = pr.commission_rows(db, e.doctor_id, start, end)
    collected, materials, c = pr.commission_of(rows, e.commission_materials)
    return CommissionOut(
        employee_id=e.id,
        doctor_id=e.doctor_id,
        mode=e.commission_materials,
        collected=collected,
        materials=materials,
        commission=c,
        rows=[CommissionRowOut(**r.__dict__) for r in rows],
    )


class MaterialIn(BaseModel):
    material_cost: AmountIn | None  # empty: back to the service's cost price


@router.put("/material-cost/{line_id}", status_code=204)
def set_material_cost(
    line_id: int, body: MaterialIn, db: DbSession, p: Principal = Edit
) -> Response:
    """The real materials or lab cost of one bill line (e.g. the lab's invoice for a crown)."""
    d = db.get(DraftLine, line_id)
    if d is None or d.parent_type != "payment_order":
        raise not_found()
    d.material_cost = body.material_cost  # audited with the line
    db.commit()
    return Response(status_code=204)
