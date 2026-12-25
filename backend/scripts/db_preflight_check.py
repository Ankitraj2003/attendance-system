"""Read-only database preflight & integrity check for Expandit HRMS.

Verifies table row counts, Alembic revision tracking, unique employee/email/user
constraints, and referential integrity without printing secrets or PII.
"""
import json
import os
import sys
from typing import Any, Dict
from urllib.parse import urlparse

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.config import normalize_database_url, settings

CORE_TABLES = [
    "users",
    "employees",
    "attendance_records",
    "leave_requests",
    "attendance_attachments",
    "work_schedules",
    "holidays",
    "notifications",
    "audit_logs",
    "departments",
]


def run_preflight(engine: Engine) -> Dict[str, Any]:
    insp = inspect(engine)
    existing_tables = sorted(insp.get_table_names())
    table_set = set(existing_tables)

    row_counts: Dict[str, Any] = {}
    checks: Dict[str, Any] = {}
    alembic_revisions = []

    with engine.connect() as conn:
        for tbl in CORE_TABLES:
            if tbl in table_set:
                row_counts[tbl] = conn.execute(text(f'SELECT COUNT(*) FROM "{tbl}"')).scalar()
            else:
                row_counts[tbl] = None

        if "alembic_version" in table_set:
            alembic_revisions = [
                row[0] for row in conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            ]

        if "users" in table_set:
            user_cols = {c["name"] for c in insp.get_columns("users")}
            checks["users_has_token_version"] = "token_version" in user_cols
            if "token_version" in user_cols:
                checks["users_invalid_token_version"] = conn.execute(
                    text("SELECT COUNT(*) FROM users WHERE token_version IS NULL OR token_version <= 0")
                ).scalar()
            else:
                checks["users_invalid_token_version"] = None

        if "employees" in table_set:
            emp_cols = {c["name"] for c in insp.get_columns("employees")}
            checks["employees_has_date_of_exit"] = "date_of_exit" in emp_cols
            checks["employees_dup_employee_id"] = conn.execute(
                text("SELECT COUNT(*) FROM (SELECT employee_id FROM employees GROUP BY employee_id HAVING COUNT(*) > 1) s")
            ).scalar()
            checks["employees_dup_normalized_email"] = conn.execute(
                text("SELECT COUNT(*) FROM (SELECT LOWER(TRIM(work_email)) FROM employees WHERE work_email IS NOT NULL AND TRIM(work_email) != '' GROUP BY LOWER(TRIM(work_email)) HAVING COUNT(*) > 1) s")
            ).scalar()
            checks["employees_missing_email"] = conn.execute(
                text("SELECT COUNT(*) FROM employees WHERE work_email IS NULL OR TRIM(work_email) = ''")
            ).scalar()
            checks["employees_null_user_id"] = conn.execute(
                text("SELECT COUNT(*) FROM employees WHERE user_id IS NULL")
            ).scalar()
            checks["employees_dup_user_id"] = conn.execute(
                text("SELECT COUNT(*) FROM (SELECT user_id FROM employees WHERE user_id IS NOT NULL GROUP BY user_id HAVING COUNT(*) > 1) s")
            ).scalar()

        if {"attendance_records", "employees"}.issubset(table_set):
            checks["orphaned_attendance_records"] = conn.execute(
                text("SELECT COUNT(*) FROM attendance_records a LEFT JOIN employees e ON a.employee_id = e.employee_id WHERE e.employee_id IS NULL")
            ).scalar()
        if {"leave_requests", "employees"}.issubset(table_set):
            checks["orphaned_leave_requests"] = conn.execute(
                text("SELECT COUNT(*) FROM leave_requests l LEFT JOIN employees e ON l.employee_id = e.employee_id WHERE e.employee_id IS NULL")
            ).scalar()
        if {"attendance_attachments", "employees"}.issubset(table_set):
            checks["orphaned_attachments"] = conn.execute(
                text("SELECT COUNT(*) FROM attendance_attachments a LEFT JOIN employees e ON a.employee_id = e.employee_id WHERE e.employee_id IS NULL")
            ).scalar()

    critical_failures = [
        key for key in (
            "employees_dup_employee_id",
            "employees_dup_normalized_email",
            "employees_dup_user_id",
            "orphaned_attendance_records",
            "orphaned_leave_requests",
            "orphaned_attachments",
        )
        if checks.get(key, 0) not in (0, None)
    ]

    return {
        "dialect": engine.dialect.name,
        "tables_present": existing_tables,
        "alembic_revisions": alembic_revisions,
        "row_counts": row_counts,
        "integrity_checks": checks,
        "critical_failures": critical_failures,
        "healthy": len(critical_failures) == 0,
    }


def main() -> int:
    load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=False)
    db_url = normalize_database_url(os.getenv("DATABASE_URL") or settings.DATABASE_URL)
    parsed = urlparse(db_url)
    target = {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "port": parsed.port,
        "database": parsed.path.lstrip("/"),
    }

    engine = create_engine(db_url)
    try:
        report = run_preflight(engine)
    finally:
        engine.dispose()

    print(json.dumps({"target": target, **report}, indent=2))
    return 0 if report["healthy"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
