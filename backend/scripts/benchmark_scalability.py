"""Phase 14: Isolated API Latency & Scalability Benchmark (Non-Destructive).

Runs strictly against an isolated in-memory database (TESTING=1) seeded with
synthetic scale data (500 employees, 5,000 attendance records) so it never
touches real local or production PostgreSQL data.
"""
import json
import logging
import os
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone

logging.getLogger("httpx").setLevel(logging.WARNING)

os.environ["TESTING"] = "1"
os.environ.setdefault("JWT_SECRET_KEY", "benchmark_isolated_secret_key_not_for_prod_2026")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from app.auth import create_access_token, get_password_hash
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AttendanceRecord, Employee, User, WorkSchedule


def seed_synthetic_scale(num_employees: int = 500, days_per_emp: int = 10):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        sched = WorkSchedule(
            schedule_name="Benchmark Shift",
            start_time="09:00",
            end_time="18:00",
            late_arrival_threshold_minutes=15,
            minimum_hours_full_day=8.0,
            minimum_hours_half_day=4.0,
        )
        db.add(sched)
        db.flush()

        admin = User(
            username="bench_admin",
            email="bench_admin@example.com",
            password_hash=get_password_hash("BenchmarkAdminPass2026!"),
            role="SUPER_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        db.add(admin)
        db.flush()

        depts = ["Engineering", "HR", "Operations", "Sales", "Design"]
        emps = []
        for i in range(1, num_employees + 1):
            emps.append(
                Employee(
                    employee_id=f"BENCH-{i:04d}",
                    employee_number=f"9{i:05d}",
                    name=f"Benchmark Employee {i}",
                    work_email=f"bench{i}@example.com",
                    department=depts[i % len(depts)],
                    designation="Software Engineer",
                    date_of_joining=date(2025, 1, 1),
                    account_status="ACTIVE",
                    employment_status="FULL_TIME",
                    token_secret=f"bench_tok_{i:04d}",
                    assigned_schedule_id=sched.id,
                )
            )
        db.bulk_save_objects(emps)
        db.flush()

        base_day = date(2026, 11, 1)
        recs = []
        t_in = datetime(2026, 11, 1, 3, 45, tzinfo=timezone.utc)
        t_out = datetime(2026, 11, 1, 12, 45, tzinfo=timezone.utc)
        for i in range(1, num_employees + 1):
            emp_id = f"BENCH-{i:04d}"
            for d in range(days_per_emp):
                recs.append(
                    AttendanceRecord(
                        employee_id=emp_id,
                        attendance_date=base_day + timedelta(days=d),
                        check_in_timestamp=t_in + timedelta(days=d),
                        check_out_timestamp=t_out + timedelta(days=d),
                        recorded_working_duration=9.0,
                        attendance_classification="PRESENT",
                        day_type="FULL_DAY",
                    )
                )
        db.bulk_save_objects(recs)
        db.commit()
        return create_access_token({"sub": "bench_admin", "role": "SUPER_ADMIN", "token_version": 1})
    finally:
        db.close()


def measure(client: TestClient, path: str, headers: dict, iterations: int = 20) -> dict:
    times_ms = []
    status_code = None
    for _ in range(iterations):
        t0 = time.perf_counter()
        res = client.get(path, headers=headers)
        elapsed = (time.perf_counter() - t0) * 1000.0
        status_code = res.status_code
        assert status_code == 200, f"{path} failed with {status_code}"
        times_ms.append(elapsed)
    times_ms.sort()
    p50 = round(statistics.median(times_ms), 2)
    p95 = round(times_ms[int(len(times_ms) * 0.95) - 1], 2)
    return {"endpoint": path, "iterations": iterations, "status": status_code, "p50_ms": p50, "p95_ms": p95}


def main():
    t_seed = time.perf_counter()
    token = seed_synthetic_scale(num_employees=500, days_per_emp=10)
    seed_ms = round((time.perf_counter() - t_seed) * 1000.0, 2)
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)

    results = [
        measure(client, "/api/health", headers, 25),
        measure(client, "/api/auth/me", headers, 25),
        measure(client, "/api/employees", headers, 15),
        measure(client, "/api/leaves", headers, 20),
        measure(client, "/api/notifications", headers, 20),
        measure(client, "/api/hr/assets", headers, 20),
        measure(client, "/api/hr/exits", headers, 20),
        measure(client, "/api/analytics/kpis?start_date=2026-11-01&end_date=2026-11-10", headers, 10),
    ]
    print(json.dumps({
        "dataset": {"employees": 500, "attendance_records": 5000, "seed_ms": seed_ms},
        "benchmarks": results,
    }, indent=2))


if __name__ == "__main__":
    main()
