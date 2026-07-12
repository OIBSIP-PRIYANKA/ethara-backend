"""One-off loader: run neon_setup.sql against a Postgres DB (e.g. Neon).

Usage (from the backend/ directory):
    # option A — read the URL from backend/.env (DATABASE_URL=...)
    python load_neon.py

    # option B — pass the URL explicitly
    python load_neon.py "postgresql://user:pass@ep-xxx.neon.tech/db?sslmode=require"
"""
import os
import sys
from pathlib import Path

import psycopg2

HERE = Path(__file__).resolve().parent
SQL_FILE = HERE / "neon_setup.sql"


def get_url() -> str:
    if len(sys.argv) > 1:
        return sys.argv[1]
    url = os.getenv("DATABASE_URL")
    if not url:
        # fall back to backend/.env
        env = HERE / ".env"
        if env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("DATABASE_URL="):
                    url = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if not url:
        sys.exit("No DATABASE_URL found. Set it in backend/.env or pass it as an argument.")
    # psycopg2 wants a plain postgresql:// URL, not the SQLAlchemy +psycopg2 form
    return url.replace("postgresql+psycopg2://", "postgresql://").replace(
        "postgres://", "postgresql://"
    )


def main():
    if not SQL_FILE.exists():
        sys.exit(f"Missing {SQL_FILE}")
    url = get_url()
    sql = SQL_FILE.read_text(encoding="utf-8")
    print(f"Connecting to {url.split('@')[-1].split('?')[0]} ...")
    conn = psycopg2.connect(url)
    conn.autocommit = True  # the file has its own BEGIN/COMMIT
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        # verify
        with conn.cursor() as cur:
            for t in ("projects", "employees", "seats", "seat_allocations"):
                cur.execute(f"SELECT count(*) FROM {t}")
                print(f"  {t}: {cur.fetchone()[0]} rows")
        print("Done — Neon database loaded.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
