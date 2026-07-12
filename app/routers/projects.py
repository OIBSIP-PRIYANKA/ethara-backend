from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from .employees import _to_out

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[schemas.ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    return db.query(models.Project).order_by(models.Project.name).all()


@router.post("", response_model=schemas.ProjectOut, status_code=201)
def create_project(payload: schemas.ProjectCreate, db: Session = Depends(get_db)):
    if db.query(models.Project).filter(models.Project.name == payload.name).first():
        raise HTTPException(status_code=409, detail="Project already exists")
    proj = models.Project(**payload.model_dump())
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return proj


@router.get("/{project_id}", response_model=schemas.ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db)):
    proj = db.query(models.Project).get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    return proj


@router.get("/{project_id}/employees", response_model=list[schemas.EmployeeOut])
def project_employees(project_id: int, db: Session = Depends(get_db)):
    proj = db.query(models.Project).get(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    emps = db.query(models.Employee).filter(models.Employee.project_id == project_id).all()
    return [_to_out(db, e) for e in emps]
