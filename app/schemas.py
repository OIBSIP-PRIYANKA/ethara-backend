from datetime import datetime, date
from typing import Optional

from pydantic import BaseModel, EmailStr, ConfigDict


# ---------- Project ----------
class ProjectBase(BaseModel):
    name: str
    description: Optional[str] = ""
    manager_name: Optional[str] = ""
    status: Optional[str] = "Active"
    home_floor: Optional[int] = None
    home_zone: Optional[str] = None


class ProjectCreate(ProjectBase):
    pass


class ProjectOut(ProjectBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


# ---------- Employee ----------
class EmployeeBase(BaseModel):
    name: str
    email: EmailStr
    department: Optional[str] = ""
    role: Optional[str] = ""
    joining_date: Optional[date] = None
    status: Optional[str] = "Active"
    project_id: Optional[int] = None


class EmployeeCreate(EmployeeBase):
    employee_code: Optional[str] = None


class EmployeeUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    department: Optional[str] = None
    role: Optional[str] = None
    joining_date: Optional[date] = None
    status: Optional[str] = None
    project_id: Optional[int] = None


class SeatBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    floor: int
    zone: str
    bay: int
    seat_number: str
    status: str


class EmployeeOut(EmployeeBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_code: str
    created_at: datetime
    updated_at: datetime
    project_name: Optional[str] = None
    seat: Optional[SeatBrief] = None


# ---------- Seat ----------
class SeatBase(BaseModel):
    floor: int
    zone: str
    bay: int
    seat_number: str
    status: Optional[str] = "Available"


class SeatCreate(SeatBase):
    pass


class SeatOut(SeatBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    allocated_employee: Optional[str] = None
    allocated_project: Optional[str] = None
    allocation_date: Optional[datetime] = None


# ---------- Allocation ----------
class AllocateRequest(BaseModel):
    employee_id: int
    seat_id: Optional[int] = None  # if omitted, system auto-suggests by proximity


class ReleaseRequest(BaseModel):
    seat_id: Optional[int] = None
    employee_id: Optional[int] = None


class AllocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    employee_id: int
    seat_id: int
    project_id: Optional[int]
    allocation_status: str
    allocation_date: datetime
    released_date: Optional[datetime]


# ---------- AI ----------
class AIQuery(BaseModel):
    query: str


class AIResponse(BaseModel):
    answer: str
    source: str = "rule-based"
    data: Optional[dict] = None
