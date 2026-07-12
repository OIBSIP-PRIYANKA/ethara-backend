"""Natural-language assistant.

Strategy: a deterministic rule-based engine resolves the query against the
database and produces structured facts + a baseline answer. When a
GEMINI_API_KEY is configured, those grounded facts are handed to Gemini to
phrase a natural answer (the LLM never invents seat data — it only rewords
facts we retrieved). Without a key, the rule-based answer is returned directly.
"""
import re
from typing import Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import models, services
from .config import settings

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
FLOOR_RE = re.compile(r"floor\s*(\d+)", re.IGNORECASE)


def _find_employee(db: Session, query: str) -> Optional[models.Employee]:
    email_match = EMAIL_RE.search(query)
    if email_match:
        emp = db.query(models.Employee).filter(
            func.lower(models.Employee.email) == email_match.group(0).lower()
        ).first()
        if emp:
            return emp

    code_match = re.search(r"\b(EMP\d+)\b", query, re.IGNORECASE)
    if code_match:
        emp = db.query(models.Employee).filter(
            func.lower(models.Employee.employee_code) == code_match.group(1).lower()
        ).first()
        if emp:
            return emp

    # Try to match a known employee name mentioned in the query.
    # Look for capitalised tokens and match against the DB.
    candidates = re.findall(r"[A-Z][a-z]+(?:\s[A-Z][a-z]+)?", query)
    # also try tokens after "employee" / "is" / "for"
    for cand in sorted(set(candidates), key=len, reverse=True):
        if cand.lower() in {"where", "which", "who", "show", "how", "floor", "zone", "project", "seat"}:
            continue
        emp = db.query(models.Employee).filter(
            models.Employee.name.ilike(f"%{cand}%")
        ).first()
        if emp:
            return emp
    return None


def _find_project(db: Session, query: str) -> Optional[models.Project]:
    projects = db.query(models.Project).all()
    q = query.lower()
    for p in sorted(projects, key=lambda x: len(x.name), reverse=True):
        if re.search(rf"\b{re.escape(p.name.lower())}\b", q):
            return p
    return None


def rule_based_answer(db: Session, query: str) -> Tuple[str, str, dict]:
    """Returns (answer, intent, structured_data)."""
    q = query.lower().strip()

    # --- Available seats (optionally by floor) ---
    if "available" in q and "seat" in q:
        floor_match = FLOOR_RE.search(query)
        base = db.query(models.Seat).filter(models.Seat.status == "Available")
        if floor_match:
            floor = int(floor_match.group(1))
            base = base.filter(models.Seat.floor == floor)
            count = base.count()
            sample = base.order_by(models.Seat.zone, models.Seat.seat_number).limit(8).all()
            seats = [services.seat_display(s) for s in sample]
            answer = f"There are {count} available seats on Floor {floor}."
            if seats:
                answer += " For example: " + "; ".join(services.seat_display(s) for s in sample[:5]) + "."
            return answer, "available_seats", {"floor": floor, "count": count, "sample": seats}
        count = base.count()
        return (
            f"There are {count} available seats across all floors.",
            "available_seats",
            {"count": count},
        )

    # --- Seats occupied for a project ---
    project_mentioned = _find_project(db, query)
    asks_project_seats = any(k in q for k in ("occupied", "how many seats", "utilization", "utilisation"))
    if project_mentioned and asks_project_seats:
        project = project_mentioned
        if project:
            allocated = db.query(models.SeatAllocation).filter(
                models.SeatAllocation.project_id == project.id,
                models.SeatAllocation.allocation_status == "Active",
            ).count()
            employees = db.query(models.Employee).filter(models.Employee.project_id == project.id).count()
            return (
                f"Project {project.name} has {allocated} seats occupied out of {employees} assigned employees.",
                "project_utilization",
                {"project": project.name, "occupied": allocated, "employees": employees},
            )

    # --- Who is sitting near X ---
    if "near" in q and ("sit" in q or "seat" in q or "me" in q):
        emp = _find_employee(db, query)
        if emp:
            seat = services.employee_seat(db, emp.id)
            if not seat:
                return f"{emp.name} does not have a seat allocated yet.", "neighbours", {}
            neighbours = (
                db.query(models.Employee, models.Seat)
                .join(models.SeatAllocation, models.SeatAllocation.employee_id == models.Employee.id)
                .join(models.Seat, models.Seat.id == models.SeatAllocation.seat_id)
                .filter(
                    models.SeatAllocation.allocation_status == "Active",
                    models.Seat.floor == seat.floor,
                    models.Seat.zone == seat.zone,
                    models.Seat.bay == seat.bay,
                    models.Employee.id != emp.id,
                )
                .limit(10)
                .all()
            )
            names = [f"{e.name} ({s.seat_number})" for e, s in neighbours]
            if names:
                answer = f"Sitting near {emp.name} (Bay {seat.bay}, Zone {seat.zone}, Floor {seat.floor}): " + ", ".join(names) + "."
            else:
                answer = f"{emp.name} currently has no colleagues seated in the same bay."
            return answer, "neighbours", {"employee": emp.name, "neighbours": names}

    # --- Which project is employee assigned to ---
    if "project" in q and ("assign" in q or "which project" in q or "my project" in q):
        emp = _find_employee(db, query)
        if emp:
            proj = emp.project.name if emp.project else "no project"
            return (
                f"{emp.name} is assigned to Project {proj}." if emp.project
                else f"{emp.name} is not assigned to any project.",
                "employee_project",
                {"employee": emp.name, "project": proj},
            )

    # --- Where is <employee> / where is my seat ---
    if "where" in q or "seat" in q or "seated" in q:
        emp = _find_employee(db, query)
        if emp:
            seat = services.employee_seat(db, emp.id)
            proj = emp.project.name if emp.project else None
            if seat:
                answer = (
                    f"{emp.name} is seated on Floor {seat.floor}, Zone {seat.zone}, "
                    f"Bay {seat.bay}, Seat {seat.seat_number}."
                )
                if proj:
                    answer += f" Assigned to Project {proj}."
                return answer, "employee_seat", {
                    "employee": emp.name,
                    "floor": seat.floor, "zone": seat.zone, "bay": seat.bay,
                    "seat_number": seat.seat_number, "project": proj,
                }
            return (
                f"{emp.name} has not been allocated a seat yet"
                + (f" (Project {proj})." if proj else "."),
                "employee_seat",
                {"employee": emp.name, "project": proj, "seat": None},
            )

    # --- Allocate a seat ---
    if "allocate" in q:
        emp = _find_employee(db, query)
        if emp:
            if services.active_allocation_for_employee(db, emp.id):
                seat = services.employee_seat(db, emp.id)
                return (
                    f"{emp.name} already has a seat: {services.seat_display(seat)}.",
                    "allocate", {"employee": emp.name},
                )
            suggestion = services.suggest_seat(db, emp)
            if suggestion:
                return (
                    f"Suggested seat for {emp.name}: {services.seat_display(suggestion)} (seat id {suggestion.id}). "
                    f"Confirm via POST /seats/allocate to complete the allocation.",
                    "allocate",
                    {"employee": emp.name, "suggested_seat_id": suggestion.id},
                )
            return "No available seats to allocate right now.", "allocate", {}
        return (
            "Please tell me which employee to allocate a seat for (name, email or code).",
            "allocate", {},
        )

    # --- Fallback ---
    summary = services.dashboard_summary(db)
    return (
        "I can help with seat locations, project assignments, available seats, neighbours and "
        f"utilization. Right now: {summary['occupied_seats']} occupied, "
        f"{summary['available_seats']} available, {summary['reserved_seats']} reserved seats.",
        "help",
        summary,
    )


def llm_answer(query: str, baseline: str, data: dict) -> Optional[str]:
    if not settings.gemini_api_key:
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        system = (
            "You are the Ethara Seat Allocation assistant. Answer the user's question in one or "
            "two concise sentences using ONLY the facts provided. Do not invent seat numbers, "
            "names or projects. If the facts are empty, say you couldn't find the information."
        )
        prompt = (
            f"User question: {query}\n\n"
            f"Retrieved facts (ground truth): {data}\n\n"
            f"Baseline answer: {baseline}\n\n"
            "Rephrase into a natural, helpful reply."
        )
        resp = client.models.generate_content(
            model=settings.ai_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                max_output_tokens=300,
            ),
        )
        return (resp.text or "").strip() or None
    except Exception:
        return None


def answer_query(db: Session, query: str) -> Tuple[str, str, dict]:
    baseline, intent, data = rule_based_answer(db, query)
    llm = llm_answer(query, baseline, data)
    if llm:
        return llm, "llm", data
    return baseline, "rule-based", data
