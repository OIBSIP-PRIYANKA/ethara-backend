from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import services
from ..database import get_db

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    return services.dashboard_summary(db)


@router.get("/project-utilization")
def project_utilization(db: Session = Depends(get_db)):
    return services.project_utilization(db)


@router.get("/floor-utilization")
def floor_utilization(db: Session = Depends(get_db)):
    return services.floor_utilization(db)
