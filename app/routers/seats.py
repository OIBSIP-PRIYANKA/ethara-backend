from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/seats", tags=["seats"])


def _seat_out(db: Session, seat: models.Seat) -> schemas.SeatOut:
    out = schemas.SeatOut.model_validate(seat)
    alloc = services.active_allocation_for_seat(db, seat.id)
    if alloc:
        out.allocated_employee = alloc.employee.name if alloc.employee else None
        out.allocated_project = alloc.project.name if alloc.project else None
        out.allocation_date = alloc.allocation_date
    return out


@router.get("", response_model=list[schemas.SeatOut])
def list_seats(
    db: Session = Depends(get_db),
    floor: Optional[int] = None,
    zone: Optional[str] = None,
    status: Optional[str] = None,
    skip: int = 0,
    limit: int = Query(100, le=1000),
):
    q = db.query(models.Seat)
    if floor is not None:
        q = q.filter(models.Seat.floor == floor)
    if zone:
        q = q.filter(models.Seat.zone == zone)
    if status:
        q = q.filter(models.Seat.status == status)
    seats = q.order_by(models.Seat.floor, models.Seat.zone, models.Seat.bay, models.Seat.seat_number)\
        .offset(skip).limit(limit).all()
    return [_seat_out(db, s) for s in seats]


@router.get("/available", response_model=list[schemas.SeatOut])
def available_seats(
    db: Session = Depends(get_db),
    floor: Optional[int] = None,
    zone: Optional[str] = None,
    limit: int = Query(100, le=1000),
):
    q = db.query(models.Seat).filter(models.Seat.status == "Available")
    if floor is not None:
        q = q.filter(models.Seat.floor == floor)
    if zone:
        q = q.filter(models.Seat.zone == zone)
    seats = q.order_by(models.Seat.floor, models.Seat.zone, models.Seat.seat_number).limit(limit).all()
    return [schemas.SeatOut.model_validate(s) for s in seats]


@router.post("", response_model=schemas.SeatOut, status_code=201)
def create_seat(payload: schemas.SeatCreate, db: Session = Depends(get_db)):
    # Rule 7: duplicate seat number on same floor/zone not allowed
    exists = db.query(models.Seat).filter(
        models.Seat.floor == payload.floor,
        models.Seat.zone == payload.zone,
        models.Seat.seat_number == payload.seat_number,
    ).first()
    if exists:
        raise HTTPException(status_code=409, detail="Seat number already exists on this floor/zone")
    seat = models.Seat(**payload.model_dump())
    db.add(seat)
    db.commit()
    db.refresh(seat)
    return _seat_out(db, seat)


@router.post("/allocate", response_model=schemas.AllocationOut)
def allocate(payload: schemas.AllocateRequest, db: Session = Depends(get_db)):
    return services.allocate_seat(db, payload.employee_id, payload.seat_id)


@router.post("/release", response_model=schemas.AllocationOut)
def release(payload: schemas.ReleaseRequest, db: Session = Depends(get_db)):
    return services.release_seat(db, payload.seat_id, payload.employee_id)


@router.get("/suggest/{employee_id}", response_model=Optional[schemas.SeatOut])
def suggest(employee_id: int, db: Session = Depends(get_db)):
    emp = db.query(models.Employee).get(employee_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    seat = services.suggest_seat(db, emp)
    return schemas.SeatOut.model_validate(seat) if seat else None
