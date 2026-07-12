"""Seed the database with realistic sample data.

Targets (per assessment spec):
  * 5,000 employees          * >= 5,500 seats
  * >= 10 projects (13 here) * >= 5 floors / >= 10 zones
  * >= 500 available seats   * >= 100 reserved seats
  * >= 50 employees pending allocation

Run:  python -m app.seed         (from the backend/ directory)
"""
import random
from datetime import date, datetime, timedelta

from .database import Base, engine, SessionLocal
from . import models

random.seed(42)

PROJECT_NAMES = [
    "Indigo", "Indreed", "Mydreed", "Preed", "Serfy", "Oreed",
    "bedegreed", "Opreed", "Serry", "Kaary", "Mered", "Talos", "Helios",
]

DEPARTMENTS = [
    "Engineering", "Product", "Design", "QA", "DevOps", "Data",
    "HR", "Finance", "Sales", "Support", "Marketing", "Operations",
]
ROLES = [
    "Software Engineer", "Senior Engineer", "Team Lead", "Manager",
    "Analyst", "Designer", "QA Engineer", "DevOps Engineer",
    "Product Manager", "Associate", "Architect", "Intern",
]
FIRST = [
    "Amit", "Priya", "Rahul", "Sneha", "Vikram", "Anjali", "Rohan", "Neha",
    "Arjun", "Divya", "Karan", "Pooja", "Sanjay", "Isha", "Nikhil", "Meera",
    "Aditya", "Kavya", "Manish", "Riya", "Suresh", "Tara", "Vishal", "Aarti",
    "Deepak", "Nisha", "Gaurav", "Shreya", "Harsh", "Anita", "Varun", "Simran",
    "Aryan", "Lakshmi", "Rajesh", "Sunita", "Kunal", "Payal", "Abhishek", "Swati",
]
LAST = [
    "Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Gupta", "Mehta",
    "Singh", "Kumar", "Das", "Rao", "Joshi", "Malhotra", "Kapoor", "Chopra",
    "Bose", "Menon", "Pillai", "Bhat", "Desai", "Shah", "Agarwal", "Pandey",
]

ZONES = ["A", "B"]        # 2 zones per floor -> 10 (floor,zone) areas
FLOORS = [1, 2, 3, 4, 5]
BAYS_PER_ZONE = 11
SEATS_PER_BAY = 50        # 5 * 2 * 11 * 50 = 5500 seats

RESERVED_TARGET = 120
MAINTENANCE_TARGET = 30
AVAILABLE_TARGET = 500    # seats deliberately left free


def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def ensure_seeded():
    """Seed only if the database has no employees yet (safe for deploy startup)."""
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(models.Employee).count() > 0:
            return False
    finally:
        db.close()
    seed()
    return True


def seed():
    reset_db()
    db = SessionLocal()
    try:
        # ---------- Projects ----------
        projects = []
        area_cycle = [(f, z) for f in FLOORS for z in ZONES]
        for i, name in enumerate(PROJECT_NAMES):
            floor, zone = area_cycle[i % len(area_cycle)]
            projects.append(models.Project(
                name=name,
                description=f"{name} project workstream at Ethara.",
                manager_name=f"{random.choice(FIRST)} {random.choice(LAST)}",
                status="Active",
                home_floor=floor,
                home_zone=zone,
            ))
        db.add_all(projects)
        db.flush()  # assign ids

        # ---------- Seats ----------
        seats = []
        for floor in FLOORS:
            for zone in ZONES:
                for bay in range(1, BAYS_PER_ZONE + 1):
                    for n in range(1, SEATS_PER_BAY + 1):
                        seats.append(models.Seat(
                            floor=floor,
                            zone=zone,
                            bay=bay,
                            seat_number=f"{zone}{bay}-{n:02d}",
                            status="Available",
                        ))
        random.shuffle(seats)
        # carve out reserved + maintenance seats
        for s in seats[:RESERVED_TARGET]:
            s.status = "Reserved"
        for s in seats[RESERVED_TARGET:RESERVED_TARGET + MAINTENANCE_TARGET]:
            s.status = "Maintenance"
        db.add_all(seats)
        db.flush()
        print(f"Created {len(projects)} projects, {len(seats)} seats")

        # ---------- Employees ----------
        employees = []
        used_emails = set()
        for i in range(1, 5001):
            fn, ln = random.choice(FIRST), random.choice(LAST)
            base_email = f"{fn.lower()}.{ln.lower()}"
            email = f"{base_email}@ethara.ai"
            suffix = 1
            while email in used_emails:
                suffix += 1
                email = f"{base_email}{suffix}@ethara.ai"
            used_emails.add(email)
            project = random.choice(projects)
            joining = date.today() - timedelta(days=random.randint(0, 1500))
            employees.append(models.Employee(
                employee_code=f"EMP{i:05d}",
                name=f"{fn} {ln}",
                email=email,
                department=random.choice(DEPARTMENTS),
                role=random.choice(ROLES),
                joining_date=joining,
                status="Active",
                project_id=project.id,
            ))
        db.add_all(employees)
        db.flush()
        print(f"Created {len(employees)} employees")

        # ---------- Allocations (proximity-aware) ----------
        # Group available seats by (floor, zone) so we can seat teams together.
        available_by_area: dict = {}
        for s in seats:
            if s.status == "Available":
                available_by_area.setdefault((s.floor, s.zone), []).append(s)

        proj_by_id = {p.id: p for p in projects}
        # How many employees to seat: leave AVAILABLE_TARGET free and >=50 pending.
        total_available = sum(len(v) for v in available_by_area.values())
        to_allocate = min(len(employees) - 60, total_available - AVAILABLE_TARGET)

        # Prioritise seating employees grouped by project.
        employees_sorted = sorted(employees, key=lambda e: e.project_id)
        allocations = []
        allocated = 0

        def take_seat(project):
            """Pop an available seat, preferring the project's home area then anywhere."""
            home = (project.home_floor, project.home_zone)
            for key in [home] + list(available_by_area.keys()):
                bucket = available_by_area.get(key)
                if bucket:
                    seat = bucket.pop()
                    if not bucket:
                        available_by_area.pop(key, None)
                    return seat
            return None

        now = datetime.utcnow()
        for emp in employees_sorted:
            if allocated >= to_allocate:
                break
            project = proj_by_id.get(emp.project_id)
            seat = take_seat(project)
            if not seat:
                break
            seat.status = "Occupied"
            allocations.append(models.SeatAllocation(
                employee_id=emp.id,
                seat_id=seat.id,
                project_id=emp.project_id,
                allocation_status="Active",
                allocation_date=now - timedelta(days=random.randint(0, 400)),
            ))
            allocated += 1

        db.bulk_save_objects(allocations)
        db.commit()

        # ---------- Report ----------
        from sqlalchemy import func
        status_counts = dict(
            db.query(models.Seat.status, func.count(models.Seat.id)).group_by(models.Seat.status).all()
        )
        active_alloc = db.query(models.SeatAllocation).filter(
            models.SeatAllocation.allocation_status == "Active"
        ).count()
        print("Seat status:", status_counts)
        print(f"Active allocations: {active_alloc}")
        print(f"Employees pending allocation: {len(employees) - active_alloc}")
        print("Seed complete.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
