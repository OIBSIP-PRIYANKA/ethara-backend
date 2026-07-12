from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import os

from .config import settings
from .database import Base, engine
from .routers import employees, projects, seats, dashboard, ai

Base.metadata.create_all(bind=engine)

# Auto-seed on first boot (e.g. on a fresh deploy). Disable with AUTO_SEED=0.
if os.getenv("AUTO_SEED", "1") == "1":
    try:
        from .seed import ensure_seeded
        ensure_seeded()
    except Exception as exc:  # pragma: no cover
        print(f"Auto-seed skipped: {exc}")

app = FastAPI(
    title="Ethara Seat Allocation & Project Mapping System",
    description="Manage seat allocation, project mapping and AI-assisted queries for ~5,000 employees.",
    version="1.0.0",
)

origins = ["*"] if settings.cors_origins == "*" else [o.strip() for o in settings.cors_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(employees.router)
app.include_router(projects.router)
app.include_router(seats.router)
app.include_router(dashboard.router)
app.include_router(ai.router)


@app.get("/", tags=["meta"])
def root():
    return {"service": "Ethara Seat Allocation API", "docs": "/docs", "status": "ok"}


@app.get("/health", tags=["meta"])
def health():
    return {"status": "healthy"}
