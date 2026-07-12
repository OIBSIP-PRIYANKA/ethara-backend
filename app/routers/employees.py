from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/employees", tags=["employees"])


def _to_out(db: Session, emp: models.Employee) -> schemas.EmployeeOut:
    seat = services.employee_seat(db, emp.id)
    out = schemas.EmployeeOut.model_validate(emp)
    out.project_name = emp.project.name if emp.project else None
    out.seat = schemas.SeatBrief.model_validate(seat) if seat else None
    return out


@router.get("", response_model=list[schemas.EmployeeOut])
def list_employees(
    db: Session = Depends(get_db),
    search: Optional[str] = Query(None, description="name, email or employee code"),
    project_id: Optional[int] = None,
    status: Optional[str] = None,
    seat_status: Optional[str] = Query(None, description="Allocated / Pending"),
    skip: int = 0,
    limit: int = Query(50, le=500),
):
    q = db.query(models.Employee)
    if search:
        like = f"%{search}%"
        q = q.filter(or_(
            models.Employee.name.ilike(like),
            models.Employee.email.ilike(like),
            models.Employee.employee_code.ilike(like),
        ))
    if project_id:
        q = q.filter(models.Employee.project_id == project_id)
    if status:
        q = q.filter(models.Employee.status == status)

    if seat_status in ("Allocated", "Pending"):
        allocated_ids = db.query(models.SeatAllocation.employee_id).filter(
            models.SeatAllocation.allocation_status == "Active"
        )
        if seat_status == "Allocated":
            q = q.filter(models.Employee.id.in_(allocated_ids))
        else:
            q = q.filter(~models.Employee.id.in_(allocated_ids))

    employees = q.order_by(models.Employee.id).offset(skip).limit(limit).all()
    return [_to_out(db, e) for e in employees]


@router.post("", response_model=schemas.EmployeeOut, status_code=201)
def create_employee(payload: schemas.EmployeeCreate, db: Session = Depends(get_db)):
    # Rule 6: duplicate email not allowed
    if db.query(models.Employee).filter(models.Employee.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Employee with this email already exists")

    if payload.project_id and not db.query(models.Project).get(payload.project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    code = payload.employee_code
    if not code:
        last = db.query(models.Employee).order_by(models.Employee.id.desc()).first()
        next_num = (last.id + 1) if last else 1
        code = f"EMP{next_num:05d}"
    elif db.query(models.Employee).filter(models.Employee.employee_code == code).first():
        raise HTTPException(status_code=409, detail="Employee code already exists")

    data = payload.model_dump(exclude={"employee_code"})
    emp = models.Employee(employee_code=code, **data)
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return _to_out(db, emp)


@router.get("/{employee_id}", response_model=schemas.EmployeeOut)
def get_employee(employee_id: int, db: Session = Depends(get_db)):
    emp = db.query(models.Employee).get(employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return _to_out(db, emp)


@router.put("/{employee_id}", response_model=schemas.EmployeeOut)
def update_employee(employee_id: int, payload: schemas.EmployeeUpdate, db: Session = Depends(get_db)):
    emp = db.query(models.Employee).get(employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    data = payload.model_dump(exclude_unset=True)
    if "email" in data and data["email"] != emp.email:
        if db.query(models.Employee).filter(models.Employee.email == data["email"]).first():
            raise HTTPException(status_code=409, detail="Email already in use")
    if data.get("project_id") and not db.query(models.Project).get(data["project_id"]):
        raise HTTPException(status_code=404, detail="Project not found")

    for k, v in data.items():
        setattr(emp, k, v)
    db.commit()
    db.refresh(emp)
    return _to_out(db, emp)


@router.delete("/{employee_id}")
def deactivate_employee(employee_id: int, db: Session = Depends(get_db)):
    emp = db.query(models.Employee).get(employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    emp.status = "Inactive"
    # release the seat so it becomes available again
    alloc = services.active_allocation_for_employee(db, emp.id)
    if alloc:
        services.release_seat(db, employee_id=emp.id)
    db.commit()
    return {"detail": f"Employee {emp.employee_code} deactivated and seat released"}
