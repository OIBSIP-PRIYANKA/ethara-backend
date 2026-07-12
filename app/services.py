"""Seat allocation domain logic and shared query helpers."""
from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models


def active_allocation_for_employee(db: Session, employee_id: int) -> Optional[models.SeatAllocation]:
    return (
        db.query(models.SeatAllocation)
        .filter(
            models.SeatAllocation.employee_id == employee_id,
            models.SeatAllocation.allocation_status == "Active",
        )
        .first()
    )


def active_allocation_for_seat(db: Session, seat_id: int) -> Optional[models.SeatAllocation]:
    return (
        db.query(models.SeatAllocation)
        .filter(
            models.SeatAllocation.seat_id == seat_id,
            models.SeatAllocation.allocation_status == "Active",
        )
        .first()
    )


def seat_display(seat: models.Seat) -> str:
    return f"Floor {seat.floor}, Zone {seat.zone}, Bay {seat.bay}, Seat {seat.seat_number}"


def suggest_seat(db: Session, employee: models.Employee) -> Optional[models.Seat]:
    """Suggest an available seat, prioritising the employee's project home area.

    Order of preference:
      1. Available seat in the project's home floor + home zone.
      2. Available seat on the project's home floor (any zone).
      3. Any available seat.
    """
    project = employee.project
    base = db.query(models.Seat).filter(models.Seat.status == "Available")

    if project and project.home_floor is not None:
        if project.home_zone:
            seat = base.filter(
                models.Seat.floor == project.home_floor,
                models.Seat.zone == project.home_zone,
            ).order_by(models.Seat.bay, models.Seat.seat_number).first()
            if seat:
                return seat
        seat = base.filter(models.Seat.floor == project.home_floor).order_by(
            models.Seat.bay, models.Seat.seat_number
        ).first()
        if seat:
            return seat

    return base.order_by(models.Seat.floor, models.Seat.zone, models.Seat.seat_number).first()


def allocate_seat(db: Session, employee_id: int, seat_id: Optional[int] = None) -> models.SeatAllocation:
    employee = db.query(models.Employee).get(employee_id)
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if employee.status != "Active":
        raise HTTPException(status_code=400, detail="Cannot allocate a seat to an inactive employee")

    # Rule 1: one employee -> one active seat
    if active_allocation_for_employee(db, employee_id):
        raise HTTPException(status_code=409, detail="Employee already has an active seat")

    if seat_id is not None:
        seat = db.query(models.Seat).get(seat_id)
        if not seat:
            raise HTTPException(status_code=404, detail="Seat not found")
    else:
        seat = suggest_seat(db, employee)
        if not seat:
            raise HTTPException(status_code=409, detail="No available seats to allocate")

    # Rule 4: reserved/maintenance seats cannot be allocated
    if seat.status == "Reserved":
        raise HTTPException(status_code=409, detail="Seat is reserved; change its status before allocating")
    if seat.status == "Maintenance":
        raise HTTPException(status_code=409, detail="Seat is under maintenance and cannot be allocated")
    # Rule 2: one seat -> one active employee
    if seat.status == "Occupied" or active_allocation_for_seat(db, seat.id):
        raise HTTPException(status_code=409, detail="Seat is already occupied")

    allocation = models.SeatAllocation(
        employee_id=employee.id,
        seat_id=seat.id,
        project_id=employee.project_id,
        allocation_status="Active",
        allocation_date=datetime.utcnow(),
    )
    seat.status = "Occupied"
    db.add(allocation)
    db.commit()
    db.refresh(allocation)
    return allocation


def release_seat(db: Session, seat_id: Optional[int] = None, employee_id: Optional[int] = None) -> models.SeatAllocation:
    if seat_id is None and employee_id is None:
        raise HTTPException(status_code=400, detail="Provide seat_id or employee_id")

    allocation = None
    if seat_id is not None:
        allocation = active_allocation_for_seat(db, seat_id)
    if allocation is None and employee_id is not None:
        allocation = active_allocation_for_employee(db, employee_id)

    if allocation is None:
        raise HTTPException(status_code=404, detail="No active allocation found to release")

    allocation.allocation_status = "Released"
    allocation.released_date = datetime.utcnow()
    # Rule 3: released seat becomes available again
    seat = db.query(models.Seat).get(allocation.seat_id)
    if seat and seat.status == "Occupied":
        seat.status = "Available"
    db.commit()
    db.refresh(allocation)
    return allocation


def employee_seat(db: Session, employee_id: int) -> Optional[models.Seat]:
    alloc = active_allocation_for_employee(db, employee_id)
    if not alloc:
        return None
    return db.query(models.Seat).get(alloc.seat_id)


def dashboard_summary(db: Session) -> dict:
    total_seats = db.query(func.count(models.Seat.id)).scalar()
    by_status = dict(
        db.query(models.Seat.status, func.count(models.Seat.id)).group_by(models.Seat.status).all()
    )
    total_employees = db.query(func.count(models.Employee.id)).scalar()
    active_employees = db.query(func.count(models.Employee.id)).filter(
        models.Employee.status == "Active"
    ).scalar()
    allocated_employee_ids = db.query(models.SeatAllocation.employee_id).filter(
        models.SeatAllocation.allocation_status == "Active"
    ).distinct().count()
    pending = active_employees - allocated_employee_ids
    return {
        "total_employees": total_employees,
        "active_employees": active_employees,
        "total_seats": total_seats,
        "occupied_seats": by_status.get("Occupied", 0),
        "available_seats": by_status.get("Available", 0),
        "reserved_seats": by_status.get("Reserved", 0),
        "maintenance_seats": by_status.get("Maintenance", 0),
        "allocated_employees": allocated_employee_ids,
        "pending_allocation": max(pending, 0),
    }


def project_utilization(db: Session) -> list:
    rows = (
        db.query(
            models.Project.id,
            models.Project.name,
            func.count(models.Employee.id),
        )
        .outerjoin(models.Employee, models.Employee.project_id == models.Project.id)
        .group_by(models.Project.id, models.Project.name)
        .all()
    )
    alloc_rows = dict(
        db.query(models.SeatAllocation.project_id, func.count(models.SeatAllocation.id))
        .filter(models.SeatAllocation.allocation_status == "Active")
        .group_by(models.SeatAllocation.project_id)
        .all()
    )
    result = []
    for pid, name, emp_count in rows:
        allocated = alloc_rows.get(pid, 0)
        result.append({
            "project_id": pid,
            "project": name,
            "employees": emp_count,
            "seats_allocated": allocated,
            "pending": max(emp_count - allocated, 0),
        })
    result.sort(key=lambda r: r["employees"], reverse=True)
    return result


def floor_utilization(db: Session) -> list:
    rows = (
        db.query(
            models.Seat.floor,
            models.Seat.status,
            func.count(models.Seat.id),
        )
        .group_by(models.Seat.floor, models.Seat.status)
        .all()
    )
    floors: dict = {}
    for floor, status, count in rows:
        f = floors.setdefault(floor, {
            "floor": floor, "total": 0, "Occupied": 0,
            "Available": 0, "Reserved": 0, "Maintenance": 0,
        })
        f["total"] += count
        f[status] = f.get(status, 0) + count
    result = list(floors.values())
    for f in result:
        f["occupancy_rate"] = round(f["Occupied"] / f["total"] * 100, 1) if f["total"] else 0.0
    result.sort(key=lambda r: r["floor"])
    return result
