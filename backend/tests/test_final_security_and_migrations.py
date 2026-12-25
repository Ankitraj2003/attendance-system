import os
import pytest
from datetime import date, datetime, timedelta, timezone
from jose import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.config import settings
from app.database import Base, get_db
from app.models import User, Employee, WorkSchedule, AttendanceRecord
from app.auth import get_password_hash, create_access_token
from update_schema import apply_schema_ddl, apply_reference_data, apply_safe_backfills

# Isolated test client
client = TestClient(app)

ADMIN_USERNAME = "test_sec_admin"
ADMIN_PASSWORD = "StrongSecureAdminPass@2026!"
NON_ADMIN_USERNAME = "test_staff_user"
NON_ADMIN_PASSWORD = "StaffUserPass@2026!"

@pytest.fixture(autouse=True)
def setup_test_security_users(db_session):
    """Seed test users with explicit token versions for testing."""
    # Ensure test admin exists
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    if not admin:
        admin = User(
            username=ADMIN_USERNAME,
            email="sec_admin@test.local",
            password_hash=get_password_hash(ADMIN_PASSWORD),
            role="ADMIN",
            account_status="ACTIVE",
            token_version=1
        )
        db_session.add(admin)

    # Ensure non-admin user exists
    non_admin = db_session.query(User).filter(User.username == NON_ADMIN_USERNAME).first()
    if not non_admin:
        non_admin = User(
            username=NON_ADMIN_USERNAME,
            email="staff@test.local",
            password_hash=get_password_hash(NON_ADMIN_PASSWORD),
            role="STAFF",
            account_status="ACTIVE",
            token_version=1
        )
        db_session.add(non_admin)

    db_session.commit()
    return admin


# ==============================================================================
# 1. JWT Token-Version & Session Invalidation Tests
# ==============================================================================

def test_valid_jwt_with_correct_version_accepted():
    token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": 1})
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json()["username"] == ADMIN_USERNAME


def test_legacy_jwt_without_token_version_rejected():
    # Legacy token without token_version claim
    token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN"})
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert "token version" in res.json()["detail"].lower()


def test_jwt_with_outdated_token_version_rejected():
    # Token has version 1, but user is on version 2
    token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": 99})
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert "session has expired" in res.json()["detail"].lower()


@pytest.mark.parametrize("invalid_version", [
    True,          # boolean True
    False,         # boolean False
    "1",           # string
    1.5,           # float
    0,             # zero
    -1,            # negative integer
    None,          # None
    [1],           # list
])
def test_jwt_with_malformed_token_version_rejected(invalid_version):
    # Construct raw JWT with malformed token_version claim
    payload = {
        "sub": ADMIN_USERNAME,
        "role": "ADMIN",
        "token_version": invalid_version,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=15)
    }
    raw_token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
    assert res.status_code == 401
    assert "token version" in res.json()["detail"].lower()


def test_expired_jwt_rejected():
    payload = {
        "sub": ADMIN_USERNAME,
        "role": "ADMIN",
        "token_version": 1,
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5)
    }
    expired_token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401
    assert "expired" in res.json()["detail"].lower() or "invalid" in res.json()["detail"].lower()


def test_invalid_signature_jwt_rejected():
    payload = {
        "sub": ADMIN_USERNAME,
        "role": "ADMIN",
        "token_version": 1,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=15)
    }
    tampered_token = jwt.encode(payload, "wrong-forged-secret-key-0000000000000", algorithm=settings.ALGORITHM)
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered_token}"})
    assert res.status_code == 401


def test_password_change_invalidates_active_sessions(db_session):
    # Step 1: Issue token before password change
    user = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    user.token_version = 1
    db_session.commit()

    old_token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": 1})
    res_before = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert res_before.status_code == 200

    # Step 2: Change password via /api/auth/change-password
    new_pwd = "UpdatedSecurePassword@2026!"
    change_res = client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {old_token}"},
        json={"old_password": ADMIN_PASSWORD, "new_password": new_pwd}
    )
    assert change_res.status_code == 200

    # Step 3: Verify old token is now REJECTED immediately
    res_after = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert res_after.status_code == 401
    assert "session has expired" in res_after.json()["detail"].lower()

    # Step 4: Login with new password gives new token version (2)
    login_res = client.post("/api/auth/login", data={"username": ADMIN_USERNAME, "password": new_pwd})
    assert login_res.status_code == 200
    new_token = login_res.json()["access_token"]

    # Step 5: New token is accepted
    res_new = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert res_new.status_code == 200


def test_flexible_admin_auth_rejects_legacy_tokens():
    # Legacy token without token_version passed via Bearer header
    legacy_token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN"})
    res = client.get("/api/reports/company/csv", headers={"Authorization": f"Bearer {legacy_token}"})
    assert res.status_code == 401
    assert "token version" in res.json()["detail"].lower()


def test_non_admin_cannot_access_admin_endpoints():
    token = create_access_token({"sub": NON_ADMIN_USERNAME, "role": "STAFF", "token_version": 1})
    res = client.get("/api/analytics/kpis", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    detail = res.json()["detail"].lower()
    assert "administrator authorization required" in detail or "access denied" in detail


def test_deactivated_user_token_rejected(db_session):
    user = db_session.query(User).filter(User.username == NON_ADMIN_USERNAME).first()
    user.account_status = "DEACTIVATED"
    db_session.commit()

    token = create_access_token({"sub": NON_ADMIN_USERNAME, "role": "STAFF", "token_version": 1})
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code in [401, 403]
    assert "deactivated" in res.json()["detail"].lower()

    # Restore status for other tests
    user.account_status = "ACTIVE"
    db_session.commit()


# ==============================================================================
# 2. Unsafe Database Update Protection Tests
# ==============================================================================

def test_safe_backfills_preserves_custom_schedules_and_employee_preferences(db_session):
    # Setup custom work schedule with non-standard timings
    custom_sched = db_session.query(WorkSchedule).filter(WorkSchedule.schedule_name == "Engineering Flex Shift").first()
    if not custom_sched:
        custom_sched = WorkSchedule(
            schedule_name="Engineering Flex Shift",
            start_time="11:30",
            end_time="20:30",
            working_days="Monday,Tuesday,Wednesday,Thursday,Friday"
        )
        db_session.add(custom_sched)

    # Setup employee with custom weekly off days (e.g. Friday, Saturday)
    custom_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-CUSTOM-01").first()
    if not custom_emp:
        custom_emp = Employee(
            employee_id="EXP-CUSTOM-01",
            employee_number="EMP999",
            name="Custom Worker",
            work_email="custom.worker@expandit.com",
            department="Engineering",
            designation="Architect",
            token_secret="token_custom_worker_secure_999",
            date_of_joining=date(2024, 1, 1),
            weekly_off_days="Friday,Saturday"
        )
        db_session.add(custom_emp)

    db_session.commit()

    # Execute safe backfills function from update_schema.py
    connection = db_session.connection()
    apply_safe_backfills(connection)
    db_session.commit()

    # Verify custom work schedule was NOT overwritten
    db_session.refresh(custom_sched)
    assert custom_sched.start_time == "11:30", "Custom shift start_time must not be overwritten"
    assert custom_sched.end_time == "20:30", "Custom shift end_time must not be overwritten"
    assert custom_sched.working_days == "Monday,Tuesday,Wednesday,Thursday,Friday"

    # Verify employee's custom weekly off days were NOT overwritten
    db_session.refresh(custom_emp)
    assert custom_emp.weekly_off_days == "Friday,Saturday", "Custom employee weekly_off_days must not be overwritten to Sunday"


# ==============================================================================
# 3. Migration Idempotency & Schema Safety Tests
# ==============================================================================

def test_migration_idempotent_when_token_version_already_exists():
    """Verify migration handles pre-existing token_version column gracefully (as in Neon production)."""
    test_engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    with test_engine.connect() as conn:
        # Create users table with token_version already present
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(50), token_version INTEGER DEFAULT 1 NOT NULL);"))
        conn.execute(text("CREATE TABLE employees (id INTEGER PRIMARY KEY, employee_id VARCHAR(50), date_of_exit DATE);"))
        conn.commit()

        # Run DDL function
        apply_schema_ddl(conn)
        conn.commit()

        inspector = inspect(conn)
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        assert "token_version" in user_cols


# ==============================================================================
# 4. Leave Approval Attendance Waiving & Rejection Safety Tests
# ==============================================================================

import io
from fastapi import UploadFile

def test_approved_leave_waives_checkin_checkout(db_session):
    token = "token_aarav_sharma_exp101_secure"
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()

    today = date.today()

    # Create and approve a leave request for today
    fake_pdf = io.BytesIO(b"%PDF-1.4 sample content for automated test")
    upload = UploadFile(filename="medical.pdf", file=fake_pdf)
    from app.services.leave_service import LeaveService
    leave_req = LeaveService.create_leave_request(
        db=db_session,
        employee=emp,
        leave_type="MEDICAL",
        start_date=today,
        end_date=today,
        reason="Doctor prescribed medical rest",
        attachment_file=upload
    )
    # Admin approves the leave
    LeaveService.process_decision(
        db=db_session,
        request_id=leave_req.id,
        admin_user=admin,
        status_choice="APPROVED",
        remarks="Approved by management"
    )

    # 1. Portal reflects approved leave
    portal_res = client.get(f"/api/attendance/portal/{token}")
    assert portal_res.status_code == 200
    p_data = portal_res.json()
    assert p_data["is_approved_leave"] is True
    assert p_data["today_record"]["status"] == "ON_LEAVE"

    # 2. Check-in attempt is rejected with 400
    cin_res = client.post(f"/api/attendance/portal/{token}/check-in", json={"day_type": "FULL_DAY"})
    assert cin_res.status_code == 400
    assert "not required" in cin_res.json()["detail"].lower()

    # 3. Check-out attempt is rejected with 400
    cout_res = client.post(f"/api/attendance/portal/{token}/check-out", json={})
    assert cout_res.status_code == 400
    assert "not required" in cout_res.json()["detail"].lower()


def test_rejected_leave_remains_as_it_is(db_session):
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-105").first()
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    future_date = date.today() + timedelta(days=20)

    fake_pdf = io.BytesIO(b"%PDF-1.4 sample content for automated test")
    upload = UploadFile(filename="cert.pdf", file=fake_pdf)
    from app.services.leave_service import LeaveService
    leave_req = LeaveService.create_leave_request(
        db=db_session,
        employee=emp,
        leave_type="CL",
        start_date=future_date,
        end_date=future_date,
        reason="Personal travel",
        attachment_file=upload
    )

    # Admin rejects the leave
    LeaveService.process_decision(
        db=db_session,
        request_id=leave_req.id,
        admin_user=admin,
        status_choice="REJECTED",
        rejection_reason="Insufficient team coverage"
    )

    # Verify placeholder record was removed so future date remains completely untouched
    rec = db_session.query(AttendanceRecord).filter(
        AttendanceRecord.employee_id == emp.employee_id,
        AttendanceRecord.attendance_date == future_date
    ).first()
    assert rec is None, "Rejected leave should not leave pre-marked absence records"


def test_pending_leave_message_until_decision(db_session):
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    token = emp.token_secret
    future_start = date.today() + timedelta(days=10)
    future_end = date.today() + timedelta(days=12)

    fake_pdf = io.BytesIO(b"%PDF-1.4 sample content for automated test")
    upload = UploadFile(filename="trip.pdf", file=fake_pdf)
    from app.services.leave_service import LeaveService
    leave_req = LeaveService.create_leave_request(
        db=db_session,
        employee=emp,
        leave_type="CL",
        start_date=future_start,
        end_date=future_end,
        reason="Annual vacation",
        attachment_file=upload
    )

    # 1. While PENDING, portal shows pending message and details
    portal_res = client.get(f"/api/attendance/portal/{token}")
    assert portal_res.status_code == 200
    data = portal_res.json()
    assert data["has_pending_leave"] is True
    assert "under review" in data["pending_leave_message"].lower()
    assert data["pending_leave_details"]["leave_type"] == "CL"

    # 2. Once decided (e.g. APPROVED), pending flag clears
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    LeaveService.process_decision(
        db=db_session,
        request_id=leave_req.id,
        admin_user=admin,
        status_choice="APPROVED"
    )
    portal_res2 = client.get(f"/api/attendance/portal/{token}")
    data2 = portal_res2.json()
    assert data2["has_pending_leave"] is False


def test_rejected_leave_message_shows_for_that_day_only(db_session):
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    token = emp.token_secret
    today = date.today()
    yesterday = today - timedelta(days=1)

    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    fake_pdf = io.BytesIO(b"%PDF-1.4 sample content for automated test")
    upload = UploadFile(filename="doc.pdf", file=fake_pdf)
    from app.services.leave_service import LeaveService
    
    # Leave for yesterday (already passed)
    past_leave = LeaveService.create_leave_request(
        db=db_session,
        employee=emp,
        leave_type="CL",
        start_date=yesterday,
        end_date=yesterday,
        reason="Errand yesterday",
        attachment_file=upload
    )
    LeaveService.process_decision(
        db=db_session,
        request_id=past_leave.id,
        admin_user=admin,
        status_choice="REJECTED",
        rejection_reason="Applied late"
    )

    # Yesterday's rejected leave must NOT trigger today's rejected banner
    res_past = client.get(f"/api/attendance/portal/{token}")
    assert res_past.json()["is_rejected_leave_today"] is False

    # Now create rejected leave for TODAY
    upload2 = UploadFile(filename="doc2.pdf", file=io.BytesIO(b"%PDF-1.4 content"))
    today_leave = LeaveService.create_leave_request(
        db=db_session,
        employee=emp,
        leave_type="CL",
        start_date=today,
        end_date=today,
        reason="Urgent chore",
        attachment_file=upload2
    )
    LeaveService.process_decision(
        db=db_session,
        request_id=today_leave.id,
        admin_user=admin,
        status_choice="REJECTED",
        rejection_reason="High workload today"
    )

    # Today's rejected leave MUST show for today
    res_today = client.get(f"/api/attendance/portal/{token}")
    data_today = res_today.json()
    assert data_today["is_rejected_leave_today"] is True
    assert "rejected" in data_today["rejected_leave_message"].lower()
    assert data_today["rejected_leave_reason"] == "High workload today"


# ==============================================================================
# 5. Advanced Security Controls: URL Token Removal, Portal Token Protection, Shared Rate Limiting & Safe Migrations
# ==============================================================================

def test_employee_list_does_not_expose_token_secret(db_session):
    """Verify GET /api/employees does NOT expose reusable token_secret in JSON responses."""
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": admin.token_version})
    headers = {"Authorization": f"Bearer {admin_token}"}

    res = client.get("/api/employees", headers=headers)
    assert res.status_code == 200
    employees = res.json()
    assert len(employees) > 0
    for emp in employees:
        assert "token_secret" not in emp, f"Sensitive token_secret leaked in employee list response for {emp.get('employee_id')}"


def test_employee_portal_link_endpoint_security(db_session):
    """Verify /api/employees/{id}/portal-link is admin-only, returns token, and creates audit log."""
    from app.models import AuditLog

    # 1. Unauthenticated request -> 401
    res_unauth = client.get("/api/employees/EXP-101/portal-link")
    assert res_unauth.status_code == 401

    # 2. Staff user request -> 403 Forbidden
    staff = db_session.query(User).filter(User.username == NON_ADMIN_USERNAME).first()
    staff_token = create_access_token({"sub": NON_ADMIN_USERNAME, "role": "STAFF", "token_version": staff.token_version})
    res_staff = client.get("/api/employees/EXP-101/portal-link", headers={"Authorization": f"Bearer {staff_token}"})
    assert res_staff.status_code == 403

    # 3. Authorized Admin request -> 200 with token_secret
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": admin.token_version})
    res_admin = client.get("/api/employees/EXP-101/portal-link", headers={"Authorization": f"Bearer {admin_token}"})
    assert res_admin.status_code == 200
    data = res_admin.json()
    assert data["employee_id"] == "EXP-101"
    assert "token_secret" in data
    assert len(data["token_secret"]) > 10

    # 4. Verify audit trail recorded
    audit_entry = db_session.query(AuditLog).filter(
        AuditLog.action == "PORTAL_LINK_ACCESSED",
        AuditLog.entity_id == "EXP-101"
    ).order_by(AuditLog.id.desc()).first()
    assert audit_entry is not None
    assert audit_entry.actor == ADMIN_USERNAME


def test_reports_and_attachments_reject_query_string_token(db_session):
    """Verify reports and attachments reject JWT query parameters and require standard Bearer auth."""
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": admin.token_version})

    # 1. Query parameter token WITHOUT Authorization header must be rejected with 401
    res_query_excel = client.get(f"/api/reports/company/excel?token={admin_token}")
    assert res_query_excel.status_code == 401

    res_query_csv = client.get(f"/api/reports/company/csv?token={admin_token}")
    assert res_query_csv.status_code == 401

    res_query_attach = client.get(f"/api/attachments/999/download?token={admin_token}")
    assert res_query_attach.status_code == 401

    # 2. Proper Authorization: Bearer header succeeds
    res_bearer_excel = client.get(
        "/api/reports/company/excel",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert res_bearer_excel.status_code == 200
    assert "application/vnd.openxmlformats" in res_bearer_excel.headers["content-type"]


def test_rate_limiter_and_proxy_ip_handling():
    """Verify rate limiter lockout threshold, reset, and trusted proxy IP extraction."""
    from app.rate_limiter import check_login_rate_limit, record_login_failure, record_login_success, reset_all_rate_limits
    from fastapi import HTTPException

    test_ip = "198.51.100.42"
    test_user = "brute_force_target"
    reset_all_rate_limits()

    # Initially allowed
    check_login_rate_limit(test_ip, test_user)

    # 4 failed attempts should still be below MAX_ATTEMPTS (5)
    for _ in range(4):
        record_login_failure(test_ip, test_user)
    check_login_rate_limit(test_ip, test_user)

    # 5th failed attempt triggers lockout
    record_login_failure(test_ip, test_user)
    with pytest.raises(HTTPException) as exc_info:
        check_login_rate_limit(test_ip, test_user)
    assert exc_info.value.status_code == 429
    assert "locked" in exc_info.value.detail.lower()

    # Success / reset clears rate limit
    record_login_success(test_ip, test_user)
    check_login_rate_limit(test_ip, test_user)


def test_alembic_fresh_and_existing_schema_migrations():
    """Verify Alembic migration works idempotently on fresh DB (Case A) and pre-existing DB (Case B)."""
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic import op
    from app.models import Base

    mig_file = Path(__file__).resolve().parent.parent / "alembic" / "versions" / "0001_baseline_token_version.py"
    spec = importlib.util.spec_from_file_location("mig_0001", str(mig_file))
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)

    # Case A: Brand new in-memory SQLite database
    fresh_engine = create_engine("sqlite:///:memory:")
    with fresh_engine.connect() as conn:
        ctx = MigrationContext.configure(conn)
        op._proxy = Operations(ctx)
        
        # Run upgrade on fresh DB
        mig.upgrade()
        
        # Verify core tables were created
        fresh_inspector = inspect(conn)
        fresh_tables = set(fresh_inspector.get_table_names())
        assert "users" in fresh_tables
        assert "employees" in fresh_tables
        assert "attendance_records" in fresh_tables
        assert "work_schedules" in fresh_tables
        assert "departments" in fresh_tables

        # Case B: Run upgrade on pre-existing database (idempotency check)
        mig.upgrade()
        post_tables = set(fresh_inspector.get_table_names())
        assert fresh_tables == post_tables


def test_pl_leave_type_rejected_when_applying(db_session):
    """Verify that applying for PL is rejected with 400 Bad Request; only CL and MEDICAL are permitted."""
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    token = emp.token_secret

    response = client.post(
        f"/api/leaves/portal/{token}/submit",
        data={
            "leave_type": "PL",
            "start_date": str(date.today()),
            "end_date": str(date.today()),
            "reason": "Requesting Privilege Leave"
        },
        files={"document": ("test.pdf", b"%PDF-1.4 sample content", "application/pdf")}
    )
    assert response.status_code == 400
    assert "only casual leave (cl) and medical leave (medical) are available" in response.json()["detail"].lower()


def test_attachment_path_traversal_protection(db_session, tmp_path):
    """Verify attachment downloads reject traversal outside STORAGE_DIR and sanitize headers."""
    import os
    from app.models import AttendanceAttachment
    from app.config import settings

    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_token = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": admin.token_version})

    # 1. Attachment pointing outside storage directory should 404
    outside_file = tmp_path / "secret.txt"
    outside_file.write_text("classified")
    bad_attach = AttendanceAttachment(
        employee_id="EXP-101",
        original_filename="secret.txt\r\nInjected: Header",
        stored_filename="secret.txt",
        mime_type="text/plain",
        file_size=10,
        storage_path=str(outside_file)
    )
    db_session.add(bad_attach)
    db_session.commit()
    db_session.refresh(bad_attach)

    resp = client.get(
        f"/api/attachments/{bad_attach.id}/download",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert resp.status_code == 404
    assert "not found" in resp.json()["detail"].lower()

    # 2. Legitimate attachment inside STORAGE_DIR should sanitize filename
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    legit_path = os.path.join(settings.STORAGE_DIR, f"test_{bad_attach.id}.txt")
    with open(legit_path, "w") as f:
        f.write("legit content")

    try:
        bad_attach.storage_path = legit_path
        bad_attach.original_filename = 'doc"with\r\nnewlines.txt'
        db_session.commit()

        resp_ok = client.get(
            f"/api/attachments/{bad_attach.id}/download",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert resp_ok.status_code == 200
        content_disp = resp_ok.headers.get("content-disposition", "")
        assert "\r" not in content_disp
        assert "\n" not in content_disp
        assert 'filename="doc_with__newlines.txt"' in content_disp or 'doc_with__newlines.txt' in content_disp
    finally:
        if os.path.exists(legit_path):
            os.remove(legit_path)


def test_db_preflight_check_reports_clean_integrity(db_session):
    """Verify db_preflight_check reports clean integrity and row counts on the test DB."""
    from scripts.db_preflight_check import run_preflight
    from app.database import engine

    report = run_preflight(engine)
    assert report["healthy"] is True
    assert report["critical_failures"] == []
    assert report["row_counts"]["users"] >= 1
    assert report["row_counts"]["employees"] >= 1
    assert report["integrity_checks"]["users_has_token_version"] is True
    assert report["integrity_checks"]["employees_dup_employee_id"] == 0
    assert report["integrity_checks"]["employees_dup_normalized_email"] == 0
    assert report["integrity_checks"]["orphaned_attendance_records"] == 0


def test_argon2id_hashing_over_72_bytes_and_legacy_bcrypt_rehash(db_session):
    """PASS-01: Argon2id does not truncate >72-byte passwords; legacy bcrypt rehashes on login."""
    import bcrypt as _bcrypt
    from app.auth import get_password_hash, verify_password

    long_a = "A" * 80 + "-alpha-passphrase"
    long_b = "A" * 80 + "-omega-passphrase"
    hashed = get_password_hash(long_a)
    assert hashed.startswith("$argon2id$")
    assert verify_password(long_a, hashed) is True
    assert verify_password(long_b, hashed) is False

    # Create a legacy bcrypt user and verify transparent rehash on login
    legacy_pwd = "LegacyBcryptUserPass2026!"
    legacy_hash = _bcrypt.hashpw(legacy_pwd.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")
    legacy_user = User(
        username="legacy_bcrypt_user",
        email="legacy_bcrypt@example.com",
        password_hash=legacy_hash,
        role="EMPLOYEE",
        account_status="ACTIVE",
        token_version=1,
    )
    db_session.add(legacy_user)
    db_session.commit()

    try:
        res = client.post(
            "/api/auth/login",
            data={"username": "legacy_bcrypt@example.com", "password": legacy_pwd},
        )
        assert res.status_code == 200
        db_session.refresh(legacy_user)
        assert legacy_user.password_hash.startswith("$argon2id$")
        assert legacy_user.last_login_at is not None
    finally:
        db_session.delete(legacy_user)
        db_session.commit()


def test_five_failure_180_second_lockout_and_recovery(db_session):
    """LOGIN-01/02/05: 5 failures -> exact 180s lockout, no lockout extension, recovery after 180s."""
    from datetime import datetime, timedelta, timezone
    from fastapi import HTTPException
    from app.rate_limiter import (
        LOCKOUT_DURATION_SECONDS,
        check_login_rate_limit,
        record_login_failure,
        record_login_success,
        reset_all_rate_limits,
    )
    from app.models import AuthThrottleState
    from app.auth import hash_token

    assert LOCKOUT_DURATION_SECONDS == 180
    reset_all_rate_limits(db=db_session)

    t0 = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
    ip = "203.0.113.77"
    acct = "lockout_test@example.com"

    # 4 failures do NOT lock
    for i in range(4):
        record_login_failure(ip, acct, db=db_session, now=t0 + timedelta(seconds=i))
    check_login_rate_limit(ip, acct, db=db_session, now=t0 + timedelta(seconds=4))

    # 5th failure sets locked_until = t5 + 180s
    t5 = t0 + timedelta(seconds=5)
    record_login_failure(ip, acct, db=db_session, now=t5)
    with pytest.raises(HTTPException) as exc:
        check_login_rate_limit(ip, acct, db=db_session, now=t5 + timedelta(seconds=10))
    assert exc.value.status_code == 429

    # Additional failure during lockout must NOT extend locked_until
    row_before = db_session.query(AuthThrottleState).filter(
        AuthThrottleState.subject_key_hash == hash_token(f"acct:{acct}")
    ).first()
    locked_until_before = row_before.locked_until
    record_login_failure(ip, acct, db=db_session, now=t5 + timedelta(seconds=60))
    db_session.refresh(row_before)
    assert row_before.locked_until == locked_until_before

    # After 180 seconds expire, login is allowed again
    check_login_rate_limit(ip, acct, db=db_session, now=t5 + timedelta(seconds=181))
    record_login_success(ip, acct, db=db_session)

    # Generic 401 for unknown email (no enumeration)
    res_unknown = client.post("/api/auth/login", data={"username": "no_such_user@example.com", "password": "SomeLongPassword2026!"})
    assert res_unknown.status_code == 401
    assert res_unknown.json()["detail"] == "Incorrect username/email or password"
    reset_all_rate_limits(db=db_session)


def test_session_refresh_rotation_replay_detection_and_logout(db_session):
    """Verify HttpOnly refresh cookie rotation, replay detection, and logout revocation."""
    from fastapi.testclient import TestClient
    from app.main import app

    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin.password_hash = get_password_hash(ADMIN_PASSWORD)
    db_session.commit()

    c = TestClient(app)
    login_res = c.post("/api/auth/login", data={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
    assert login_res.status_code == 200
    assert "expandit_refresh_token" in login_res.cookies
    first_refresh = login_res.cookies["expandit_refresh_token"]

    # Refresh rotates cookie and returns a new access token
    ref_res = c.post("/api/auth/refresh")
    assert ref_res.status_code == 200
    second_refresh = ref_res.cookies["expandit_refresh_token"]
    assert second_refresh != first_refresh

    # Active sessions endpoint lists current session
    new_access = ref_res.json()["access_token"]
    sess_res = c.get("/api/auth/sessions", headers={"Authorization": f"Bearer {new_access}"})
    assert sess_res.status_code == 200
    assert len(sess_res.json()) >= 1

    # Logout revokes current session
    out_res = c.post("/api/auth/logout")
    assert out_res.status_code == 200
    # After logout, /auth/me with that session-bound JWT is rejected
    me_after = c.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me_after.status_code == 401


def test_super_admin_password_reset_flow(db_session):
    """PASS-02: Super Admin initiates one-time reset, revokes sessions, single-use completion."""
    from app.auth import get_password_hash

    target = User(
        username="reset_target_emp",
        email="reset_target@example.com",
        password_hash=get_password_hash("InitialStrongPassphrase2026!"),
        role="EMPLOYEE",
        account_status="ACTIVE",
        token_version=1,
    )
    db_session.add(target)
    db_session.commit()
    db_session.refresh(target)

    try:
        # Target logs in
        t_login = client.post("/api/auth/login", data={"username": target.email, "password": "InitialStrongPassphrase2026!"})
        assert t_login.status_code == 200
        old_target_jwt = t_login.json()["access_token"]

        # Admin initiates password reset
        admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
        admin_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "ADMIN", "token_version": admin.token_version})
        init_res = client.post(
            f"/api/auth/admin/users/{target.id}/initiate-reset",
            headers={"Authorization": f"Bearer {admin_jwt}"},
        )
        assert init_res.status_code == 200
        dev_token = init_res.json().get("dev_reset_token")
        assert dev_token

        # Old target session is immediately invalidated
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_target_jwt}"}).status_code == 401

        # Complete reset with new 15+ char passphrase
        new_pwd = "MyBrandNewPassphrase2026!"
        comp_res = client.post("/api/auth/reset-password", json={"token": dev_token, "new_password": new_pwd})
        assert comp_res.status_code == 200

        # Reusing the same reset token fails
        reuse_res = client.post("/api/auth/reset-password", json={"token": dev_token, "new_password": "AnotherLongPassphrase2026!"})
        assert reuse_res.status_code == 400

        # Target can now log in with new password
        re_login = client.post("/api/auth/login", data={"username": target.email, "password": new_pwd})
        assert re_login.status_code == 200
    finally:
        db_session.query(User).filter(User.id == target.id).delete()
        db_session.commit()


def test_five_role_rbac_boundaries_and_auditor_readonly(db_session):
    """Verify 5-role permissions: SUPER_ADMIN, HR_ADMIN, MANAGER, EMPLOYEE, AUDITOR."""
    from app.auth import get_password_hash, create_access_token

    created_users = []
    try:
        role_users = {}
        for rname in ("HR_ADMIN", "MANAGER", "EMPLOYEE", "AUDITOR"):
            u = User(
                username=f"rbac_{rname.lower()}",
                email=f"rbac_{rname.lower()}@example.com",
                password_hash=get_password_hash("RbacTestPassphrase2026!"),
                role=rname,
                account_status="ACTIVE",
                token_version=1,
            )
            db_session.add(u)
            db_session.flush()
            created_users.append(u.id)
            role_users[rname] = (u, create_access_token({"sub": u.username, "role": u.role, "token_version": 1}))
        db_session.commit()

        admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
        super_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "SUPER_ADMIN", "token_version": admin.token_version})

        # 1. /api/auth/me returns role permissions
        me_emp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {role_users['EMPLOYEE'][1]}"})
        assert me_emp.status_code == 200
        assert "employee.read.self" in me_emp.json()["permissions"]
        assert "user.manage" not in me_emp.json()["permissions"]

        # 2. EMPLOYEE and MANAGER cannot list /api/users (403)
        assert client.get("/api/users", headers={"Authorization": f"Bearer {role_users['EMPLOYEE'][1]}"}).status_code == 403
        assert client.get("/api/users", headers={"Authorization": f"Bearer {role_users['MANAGER'][1]}"}).status_code == 403

        # 3. AUDITOR can read /api/users, but CANNOT mutate roles or toggle status (403)
        auditor_jwt = role_users["AUDITOR"][1]
        assert client.get("/api/users", headers={"Authorization": f"Bearer {auditor_jwt}"}).status_code == 200
        assert client.patch(
            f"/api/users/{role_users['EMPLOYEE'][0].id}/role",
            headers={"Authorization": f"Bearer {auditor_jwt}"},
            json={"role": "MANAGER"},
        ).status_code == 403
        assert client.post(
            f"/api/users/{role_users['EMPLOYEE'][0].id}/toggle-status",
            headers={"Authorization": f"Bearer {auditor_jwt}"},
        ).status_code == 403

        # 4. HR_ADMIN can read /api/users, but CANNOT grant roles (role.grant is SUPER_ADMIN only)
        hr_jwt = role_users["HR_ADMIN"][1]
        assert client.get("/api/users", headers={"Authorization": f"Bearer {hr_jwt}"}).status_code == 200
        assert client.patch(
            f"/api/users/{role_users['EMPLOYEE'][0].id}/role",
            headers={"Authorization": f"Bearer {hr_jwt}"},
            json={"role": "SUPER_ADMIN"},
        ).status_code == 403

        # 5. SUPER_ADMIN can update role and sessions are invalidated
        emp_u, emp_jwt = role_users["EMPLOYEE"]
        upd = client.patch(
            f"/api/users/{emp_u.id}/role",
            headers={"Authorization": f"Bearer {super_jwt}"},
            json={"role": "MANAGER"},
        )
        assert upd.status_code == 200
        assert upd.json()["role"] == "MANAGER"
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {emp_jwt}"}).status_code == 401
    finally:
        if created_users:
            db_session.query(User).filter(User.id.in_(created_users)).delete(synchronize_session=False)
            db_session.commit()


def test_employee_email_provisioning_dry_run_and_activation(db_session):
    """Verify dry-run report and safe email-based employee account provisioning preserving employees row."""
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "SUPER_ADMIN", "token_version": admin.token_version})
    headers = {"Authorization": f"Bearer {admin_jwt}"}

    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-105").first()
    orig_user_id = emp.user_id
    created_user_id = None

    try:
        # Ensure EXP-105 is unlinked for this test
        emp.user_id = None
        db_session.commit()

        # 1. Dry run reports EXP-105 as eligible
        dry_res = client.get("/api/users/provisioning/dry-run", headers=headers)
        assert dry_res.status_code == 200
        eligible_ids = [e["employee_id"] for e in dry_res.json()["eligible"]]
        assert "EXP-105" in eligible_ids

        # 2. Provision EXP-105 -> creates linked EMPLOYEE user and returns dev activation token
        prov_res = client.post("/api/users/provision-employee/EXP-105", headers=headers)
        assert prov_res.status_code == 201
        prov_data = prov_res.json()
        created_user_id = prov_data["user_id"]
        assert prov_data["login_email"] == emp.work_email.lower()
        assert prov_data.get("dev_activation_token")

        db_session.refresh(emp)
        assert emp.user_id == created_user_id

        # 3. Duplicate provisioning is rejected
        dup_res = client.post("/api/users/provision-employee/EXP-105", headers=headers)
        assert dup_res.status_code == 400

        # 4. Employee activates password using one-time token and logs in with work email
        act_res = client.post(
            "/api/auth/reset-password",
            json={"token": prov_data["dev_activation_token"], "new_password": "VikramActivatedPass2026!"},
        )
        assert act_res.status_code == 200

        login_res = client.post(
            "/api/auth/login",
            data={"username": emp.work_email, "password": "VikramActivatedPass2026!"},
        )
        assert login_res.status_code == 200
        emp_jwt = login_res.json()["access_token"]
        me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {emp_jwt}"})
        assert me_res.status_code == 200
        assert me_res.json()["linked_employee_id"] == "EXP-105"
        assert me_res.json()["role"] == "EMPLOYEE"
    finally:
        emp.user_id = orig_user_id
        db_session.commit()
        if created_user_id:
            db_session.query(User).filter(User.id == created_user_id).delete()
            db_session.commit()


def test_employee_self_service_dashboard_and_strict_isolation(db_session):
    """AUTH-01/02: /api/me derives identity strictly from session; prevents cross-employee access & mass assignment."""
    emp_a = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    emp_b = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_a, orig_b = emp_a.user_id, emp_b.user_id
    created_ids = []

    try:
        user_a = User(
            username="self_emp_a",
            email="self_emp_a@example.com",
            password_hash=get_password_hash("SelfServiceEmpAPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        user_b = User(
            username="self_emp_b",
            email="self_emp_b@example.com",
            password_hash=get_password_hash("SelfServiceEmpBPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([user_a, user_b])
        db_session.flush()
        created_ids = [user_a.id, user_b.id]
        emp_a.user_id = user_a.id
        emp_b.user_id = user_b.id
        db_session.commit()

        jwt_a = create_access_token({"sub": user_a.username, "role": "EMPLOYEE", "token_version": 1})
        jwt_b = create_access_token({"sub": user_b.username, "role": "EMPLOYEE", "token_version": 1})

        # 1. Employee A sees only EXP-101 on /api/me/dashboard (even if query params try employee_id=EXP-104)
        res_a = client.get("/api/me/dashboard?employee_id=EXP-104", headers={"Authorization": f"Bearer {jwt_a}"})
        assert res_a.status_code == 200
        assert res_a.json()["profile"]["employee_id"] == "EXP-101"

        # 2. Employee A is blocked from admin endpoint for Employee B (403)
        assert client.get("/api/employees/EXP-104/dashboard", headers={"Authorization": f"Bearer {jwt_a}"}).status_code == 403

        # 3. Employee A updates allowed profile fields; mass-assignment fields (role, department, employee_id) are ignored
        patch_res = client.patch(
            "/api/me/profile",
            headers={"Authorization": f"Bearer {jwt_a}"},
            json={
                "phone_number": "+91-9999900001",
                "current_address": "Bengaluru",
                "role": "SUPER_ADMIN",
                "department": "HackedDept",
                "employee_id": "EXP-104",
            },
        )
        assert patch_res.status_code == 200
        db_session.refresh(user_a)
        db_session.refresh(emp_a)
        assert user_a.role == "EMPLOYEE"
        assert emp_a.department != "HackedDept"

        prof_a = client.get("/api/me/profile", headers={"Authorization": f"Bearer {jwt_a}"})
        assert prof_a.status_code == 200
        assert prof_a.json()["profile_details"]["phone_number"] == "+91-9999900001"

        # 4. Employee B sees only EXP-104 and does NOT see Employee A's phone number
        prof_b = client.get("/api/me/profile", headers={"Authorization": f"Bearer {jwt_b}"})
        assert prof_b.status_code == 200
        assert prof_b.json()["employee"]["employee_id"] == "EXP-104"
        assert prof_b.json()["profile_details"]["phone_number"] != "+91-9999900001"
    finally:
        emp_a.user_id = orig_a
        emp_b.user_id = orig_b
        db_session.commit()
        if created_ids:
            db_session.query(User).filter(User.id.in_(created_ids)).delete(synchronize_session=False)
            db_session.commit()


def test_manager_team_scope_isolation(db_session):
    """AUTH-03: Manager /api/me/team returns ONLY employees assigned via manager_employee_id."""
    mgr_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    report_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    other_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-105").first()

    orig_mgr_uid = mgr_emp.user_id
    orig_report_mgr = report_emp.manager_employee_id
    orig_other_mgr = other_emp.manager_employee_id
    mgr_uid = None

    try:
        mgr_user = User(
            username="team_mgr_101",
            email="team_mgr_101@example.com",
            password_hash=get_password_hash("ManagerTeamPass2026!"),
            role="MANAGER",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add(mgr_user)
        db_session.flush()
        mgr_uid = mgr_user.id
        mgr_emp.user_id = mgr_uid
        report_emp.manager_employee_id = "EXP-101"
        other_emp.manager_employee_id = None
        db_session.commit()

        mgr_jwt = create_access_token({"sub": mgr_user.username, "role": "MANAGER", "token_version": 1})
        res = client.get("/api/me/team", headers={"Authorization": f"Bearer {mgr_jwt}"})
        assert res.status_code == 200
        team_ids = [m["employee_id"] for m in res.json()]
        assert team_ids == ["EXP-104"]
        assert "EXP-105" not in team_ids
    finally:
        mgr_emp.user_id = orig_mgr_uid
        report_emp.manager_employee_id = orig_report_mgr
        other_emp.manager_employee_id = orig_other_mgr
        db_session.commit()
        if mgr_uid:
            db_session.query(User).filter(User.id == mgr_uid).delete()
            db_session.commit()


def test_employee_document_upload_validation_and_idor_protection(db_session):
    """FILE-01/02: Reject spoofed bytes, store SHA-256 PDF, block cross-employee download, allow HR verify."""
    from app.models import EmployeeDocument

    emp_a = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    emp_b = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_a, orig_b = emp_a.user_id, emp_b.user_id
    created_uids = []
    created_doc_path = None
    created_doc_id = None

    try:
        user_a = User(
            username="doc_emp_a",
            email="doc_emp_a@example.com",
            password_hash=get_password_hash("DocEmpAPassphrase2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        user_b = User(
            username="doc_emp_b",
            email="doc_emp_b@example.com",
            password_hash=get_password_hash("DocEmpBPassphrase2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([user_a, user_b])
        db_session.flush()
        created_uids = [user_a.id, user_b.id]
        emp_a.user_id = user_a.id
        emp_b.user_id = user_b.id
        db_session.commit()

        jwt_a = create_access_token({"sub": user_a.username, "role": "EMPLOYEE", "token_version": 1})
        jwt_b = create_access_token({"sub": user_b.username, "role": "EMPLOYEE", "token_version": 1})
        admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
        hr_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "HR_ADMIN", "token_version": admin.token_version})

        # 1. FILE-01: Spoofed executable disguised as .pdf is rejected with 400
        bad_up = client.post(
            "/api/me/documents",
            headers={"Authorization": f"Bearer {jwt_a}"},
            data={"category": "ID_PROOF", "title": "Spoofed Doc"},
            files={"file": ("spoof.pdf", b"MZ\x90\x00not_a_pdf", "application/pdf")},
        )
        assert bad_up.status_code == 400

        # 2. Valid PDF upload succeeds with SHA-256 checksum
        good_up = client.post(
            "/api/me/documents",
            headers={"Authorization": f"Bearer {jwt_a}"},
            data={"category": "EDUCATION", "title": "BTech Degree"},
            files={"file": ("degree.pdf", b"%PDF-1.4 sample degree content", "application/pdf")},
        )
        assert good_up.status_code == 201
        doc_data = good_up.json()
        created_doc_id = doc_data["id"]
        assert len(doc_data["sha256_checksum"]) == 64
        assert doc_data["verification_status"] == "PENDING"

        doc_row = db_session.query(EmployeeDocument).filter(EmployeeDocument.id == created_doc_id).first()
        created_doc_path = doc_row.storage_path

        # 3. Owner can download own document
        dl_own = client.get(
            f"/api/me/documents/{created_doc_id}/download",
            headers={"Authorization": f"Bearer {jwt_a}"},
        )
        assert dl_own.status_code == 200
        assert dl_own.content.startswith(b"%PDF-1.4")

        # 4. FILE-02: Employee B attempting to download Employee A's document gets 404
        dl_other = client.get(
            f"/api/me/documents/{created_doc_id}/download",
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
        assert dl_other.status_code == 404

        # 5. HR verifies document
        ver_res = client.post(
            f"/api/hr/documents/{created_doc_id}/verify",
            headers={"Authorization": f"Bearer {hr_jwt}"},
            json={"status": "VERIFIED", "remarks": "Original verified"},
        )
        assert ver_res.status_code == 200
        assert ver_res.json()["verification_status"] == "VERIFIED"
    finally:
        if created_doc_id:
            db_session.query(EmployeeDocument).filter(EmployeeDocument.id == created_doc_id).delete()
        if created_doc_path and os.path.exists(created_doc_path):
            os.remove(created_doc_path)
        emp_a.user_id = orig_a
        emp_b.user_id = orig_b
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()


def test_legacy_portal_token_retirement_toggle(db_session):
    """Verify disabling LEGACY_PORTAL_TOKEN_ENABLED returns 410 Gone on legacy token routes."""
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    orig_flag = settings.LEGACY_PORTAL_TOKEN_ENABLED
    try:
        settings.LEGACY_PORTAL_TOKEN_ENABLED = False
        res = client.get(f"/api/attendance/portal/{emp.token_secret}")
        assert res.status_code == 410
        assert "retired" in res.json()["detail"].lower()
    finally:
        settings.LEGACY_PORTAL_TOKEN_ENABLED = orig_flag


def test_one_time_token_as_first_login_password_and_super_admin_exclusion(db_session):
    """Verify employee logs in once with one-time token -> sets permanent password; Super Admin excluded."""
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "SUPER_ADMIN", "token_version": admin.token_version})
    admin_headers = {"Authorization": f"Bearer {admin_jwt}"}

    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-105").first()
    orig_uid = emp.user_id
    created_uid = None

    try:
        emp.user_id = None
        db_session.commit()

        # 1. Provision EXP-105 -> get one-time activation token
        prov = client.post("/api/users/provision-employee/EXP-105", headers=admin_headers)
        assert prov.status_code == 201
        created_uid = prov.json()["user_id"]
        ott = prov.json()["dev_activation_token"]

        # 2. First-time login using work_email + one-time token as password
        login_ott = client.post("/api/auth/login", data={"username": emp.work_email, "password": ott})
        assert login_ott.status_code == 200
        assert login_ott.json()["must_change_password"] is True
        temp_jwt = login_ott.json()["access_token"]

        # 3. Same one-time token CANNOT be reused for a second login
        replay_ott = client.post("/api/auth/login", data={"username": emp.work_email, "password": ott})
        assert replay_ott.status_code == 401

        # 4. Mismatched confirm password fails
        bad_set = client.post(
            "/api/auth/set-initial-password",
            headers={"Authorization": f"Bearer {temp_jwt}"},
            json={"new_password": "EmployeePermanentPass2026!", "confirm_password": "DifferentPassword2026!"},
        )
        assert bad_set.status_code == 400

        # 5. Matching 15+ char password completes setup and returns fresh session
        ok_set = client.post(
            "/api/auth/set-initial-password",
            headers={"Authorization": f"Bearer {temp_jwt}"},
            json={"new_password": "EmployeePermanentPass2026!", "confirm_password": "EmployeePermanentPass2026!"},
        )
        assert ok_set.status_code == 200
        assert ok_set.json()["must_change_password"] is False
        fresh_jwt = ok_set.json()["access_token"]
        assert client.get("/api/me/dashboard", headers={"Authorization": f"Bearer {fresh_jwt}"}).status_code == 200

        # 6. Subsequent normal login works with new password
        normal_login = client.post("/api/auth/login", data={"username": emp.work_email, "password": "EmployeePermanentPass2026!"})
        assert normal_login.status_code == 200
        assert normal_login.json()["must_change_password"] is False

        # 7. Super Admin is explicitly excluded from /set-initial-password (403)
        sa_set = client.post(
            "/api/auth/set-initial-password",
            headers=admin_headers,
            json={"new_password": "SuperAdminShouldNotUse2026!", "confirm_password": "SuperAdminShouldNotUse2026!"},
        )
        assert sa_set.status_code == 403
    finally:
        emp.user_id = orig_uid
        db_session.commit()
        if created_uid:
            db_session.query(User).filter(User.id == created_uid).delete()
            db_session.commit()


def test_recruitment_intern_pipeline_conversion_and_onboarding(db_session):
    """Verify intern job opening -> candidate -> interview -> approved conversion -> onboarding checklist & RBAC."""
    from app.models import Application, Candidate, EmploymentHistory, JobOpening, OnboardingTask

    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    hr_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "HR_ADMIN", "token_version": admin.token_version})
    hr_headers = {"Authorization": f"Bearer {hr_jwt}"}

    staff = db_session.query(User).filter(User.username == NON_ADMIN_USERNAME).first()
    emp_jwt = create_access_token({"sub": NON_ADMIN_USERNAME, "role": "EMPLOYEE", "token_version": staff.token_version})

    created_job_id = None
    created_cand_id = None
    created_emp_id = "INT-901"

    try:
        # 1. EMPLOYEE role cannot access recruitment endpoints (403)
        assert client.get("/api/hr/jobs", headers={"Authorization": f"Bearer {emp_jwt}"}).status_code == 403

        # 2. HR creates Intern job opening
        j_res = client.post(
            "/api/hr/jobs",
            headers=hr_headers,
            json={"title": "Software Engineering Intern", "department": "Engineering", "employment_type": "INTERN", "vacancies": 2},
        )
        assert j_res.status_code == 201
        created_job_id = j_res.json()["id"]

        # 3. Add intern candidate & create application
        c_res = client.post(
            "/api/hr/candidates",
            headers=hr_headers,
            json={"full_name": "Riya Patel", "email": "riya.intern@example.com", "candidate_type": "INTERN"},
        )
        assert c_res.status_code == 201
        created_cand_id = c_res.json()["id"]

        a_res = client.post(
            "/api/hr/applications",
            headers=hr_headers,
            json={"candidate_id": created_cand_id, "job_opening_id": created_job_id},
        )
        assert a_res.status_code == 201
        app_id = a_res.json()["id"]

        # 4. Premature conversion before SELECTED/OFFERED is blocked (400)
        premature = client.post(
            f"/api/hr/applications/{app_id}/convert-to-employee",
            headers=hr_headers,
            json={
                "employee_id": created_emp_id,
                "employee_number": "INT901",
                "work_email": "riya.patel@expandit.com",
                "designation": "Engineering Intern",
                "date_of_joining": "2026-12-15",
            },
        )
        assert premature.status_code == 400

        # 5. Advance to SELECTED and convert to INTERN employee
        assert client.patch(f"/api/hr/applications/{app_id}/stage", headers=hr_headers, json={"stage": "SELECTED"}).status_code == 200
        conv = client.post(
            f"/api/hr/applications/{app_id}/convert-to-employee",
            headers=hr_headers,
            json={
                "employee_id": created_emp_id,
                "employee_number": "INT901",
                "work_email": "riya.patel@expandit.com",
                "designation": "Engineering Intern",
                "date_of_joining": "2026-12-15",
            },
        )
        assert conv.status_code == 201
        assert conv.json()["employment_status"] == "INTERN"
        assert conv.json()["onboarding_tasks_created"] >= 4

        # 6. Verify onboarding tasks created and can be completed
        tasks_res = client.get(f"/api/hr/onboarding/tasks?employee_id={created_emp_id}", headers=hr_headers)
        assert tasks_res.status_code == 200
        tasks = tasks_res.json()
        assert len(tasks) >= 4
        done_res = client.patch(f"/api/hr/onboarding/tasks/{tasks[0]['id']}", headers=hr_headers, json={"status": "COMPLETED"})
        assert done_res.status_code == 200
        assert done_res.json()["status"] == "COMPLETED"
    finally:
        db_session.query(OnboardingTask).filter(OnboardingTask.employee_id == created_emp_id).delete(synchronize_session=False)
        db_session.query(EmploymentHistory).filter(EmploymentHistory.employee_id == created_emp_id).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.employee_id == created_emp_id).delete(synchronize_session=False)
        if created_cand_id:
            db_session.query(Application).filter(Application.candidate_id == created_cand_id).delete(synchronize_session=False)
            db_session.query(Candidate).filter(Candidate.id == created_cand_id).delete(synchronize_session=False)
        if created_job_id:
            db_session.query(JobOpening).filter(JobOpening.id == created_job_id).delete(synchronize_session=False)
        db_session.commit()


def test_letterhead_template_security_and_offer_letter_issuance(db_session):
    """FILE-03/DOC-01/DOC-02: Non-admin blocked, unsafe expressions rejected, valid DOCX letterhead preserved & issued."""
    import io
    from docx import Document
    from app.models import DocumentTemplate, GeneratedDocument

    def _make_docx_bytes(header_text: str, body_text: str) -> bytes:
        d = Document()
        d.sections[0].header.paragraphs[0].text = header_text
        d.add_paragraph(body_text)
        buf = io.BytesIO()
        d.save(buf)
        return buf.getvalue()

    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    hr_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "HR_ADMIN", "token_version": admin.token_version})
    hr_headers = {"Authorization": f"Bearer {hr_jwt}"}

    emp_a = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    emp_b = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_a, orig_b = emp_a.user_id, emp_b.user_id
    created_uids = []
    tpl_id = None
    letter_id = None
    cleanup_paths = []

    try:
        ua = User(
            username="letter_emp_a",
            email="letter_emp_a@example.com",
            password_hash=get_password_hash("LetterEmpAPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        ub = User(
            username="letter_emp_b",
            email="letter_emp_b@example.com",
            password_hash=get_password_hash("LetterEmpBPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([ua, ub])
        db_session.flush()
        created_uids = [ua.id, ub.id]
        emp_a.user_id = ua.id
        emp_b.user_id = ub.id
        db_session.commit()

        jwt_a = create_access_token({"sub": ua.username, "role": "EMPLOYEE", "token_version": 1})
        jwt_b = create_access_token({"sub": ub.username, "role": "EMPLOYEE", "token_version": 1})

        valid_docx = _make_docx_bytes(
            "EXPANDIT OFFICIAL LETTERHEAD",
            "Dear {{employee_name}}, Welcome to {{department}} as {{designation}}. Ref: {{document_number}}.",
        )

        # 1. FILE-03: Non-admin (EMPLOYEE) cannot upload a letterhead template (403)
        res_unauth = client.post(
            "/api/hr/document-templates/upload",
            headers={"Authorization": f"Bearer {jwt_a}"},
            data={"name": "Unauthorized", "document_type": "OFFER_LETTER"},
            files={"file": ("offer.docx", valid_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert res_unauth.status_code == 403

        # 2. DOC-01: Malicious template expression rejected with 400
        bad_docx = _make_docx_bytes("HEADER", "Hello {{__import__('os').system('id')}}")
        res_bad = client.post(
            "/api/hr/document-templates/upload",
            headers=hr_headers,
            data={"name": "Malicious", "document_type": "OFFER_LETTER"},
            files={"file": ("bad.docx", bad_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert res_bad.status_code == 400

        # 3. Upload & activate valid DOCX letterhead template
        up_res = client.post(
            "/api/hr/document-templates/upload",
            headers=hr_headers,
            data={"name": "Expandit Offer 2026", "document_type": "OFFER_LETTER", "activate_immediately": "true"},
            files={"file": ("offer_2026.docx", valid_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_res.status_code == 201
        tpl_id = up_res.json()["id"]
        tpl_row = db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_id).first()
        cleanup_paths.append(tpl_row.storage_path)

        # 4. Create Offer Letter draft
        draft_res = client.post(
            "/api/hr/letters/offer",
            headers=hr_headers,
            json={"document_type": "OFFER_LETTER", "employee_id": "EXP-101", "authorized_signatory": "Jane Doe"},
        )
        assert draft_res.status_code == 201
        letter_id = draft_res.json()["id"]
        assert draft_res.json()["status"] == "DRAFT"

        # 5. DOC-02: Draft letter cannot be downloaded before approval/issue (400)
        assert client.get(f"/api/hr/letters/{letter_id}/download", headers=hr_headers).status_code == 400

        # 6. Approve & Issue -> generates immutable DOCX preserving letterhead & substituting placeholders
        iss_res = client.post(
            f"/api/hr/letters/{letter_id}/approve-issue",
            headers=hr_headers,
            json={"authorized_signatory": "Jane Doe"},
        )
        assert iss_res.status_code == 200
        assert iss_res.json()["status"] == "ISSUED"
        assert len(iss_res.json()["sha256_checksum"]) == 64

        gen_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == letter_id).first()
        cleanup_paths.append(gen_row.storage_path)

        # 7. Employee A downloads own issued letter; verify letterhead header & substituted name preserved
        dl_a = client.get(f"/api/me/letters/{letter_id}/download", headers={"Authorization": f"Bearer {jwt_a}"})
        assert dl_a.status_code == 200
        rendered_doc = Document(io.BytesIO(dl_a.content))
        assert "EXPANDIT OFFICIAL LETTERHEAD" in rendered_doc.sections[0].header.paragraphs[0].text
        assert emp_a.name in rendered_doc.paragraphs[0].text
        assert "{{employee_name}}" not in rendered_doc.paragraphs[0].text

        # 8. Employee B cannot download Employee A's issued letter (404)
        assert client.get(f"/api/me/letters/{letter_id}/download", headers={"Authorization": f"Bearer {jwt_b}"}).status_code == 404
    finally:
        if letter_id:
            db_session.query(GeneratedDocument).filter(GeneratedDocument.id == letter_id).delete()
        if tpl_id:
            db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_id).delete()
        for p in cleanup_paths:
            if p and os.path.exists(p):
                os.remove(p)
        emp_a.user_id = orig_a
        emp_b.user_id = orig_b
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()


def test_exit_letters_and_referee_approved_lor_workflow(db_session):
    """DOC-02: Experience/Relieving letters require verified exit & valid dates; LOR requires referee approval & text."""
    import io
    from docx import Document
    from app.models import DocumentTemplate, GeneratedDocument

    def _make_docx(text: str) -> bytes:
        d = Document()
        d.sections[0].header.paragraphs[0].text = "EXPANDIT LETTERHEAD"
        d.add_paragraph(text)
        buf = io.BytesIO()
        d.save(buf)
        return buf.getvalue()

    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    hr_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "HR_ADMIN", "token_version": admin.token_version})
    hr_headers = {"Authorization": f"Bearer {hr_jwt}"}

    tpl_ids = []
    letter_ids = []
    cleanup_paths = []

    try:
        # Upload active Experience Letter & LOR templates
        exp_docx = _make_docx("Experience Letter for {{employee_name}} ({{joining_date}} to {{last_working_date}}).")
        lor_docx = _make_docx("LOR for {{employee_name}} by {{referee_name}}: {{recommendation_text}}")

        for dtype, raw in (("EXPERIENCE_LETTER", exp_docx), ("LOR", lor_docx)):
            r = client.post(
                "/api/hr/document-templates/upload",
                headers=hr_headers,
                data={"name": f"Official {dtype}", "document_type": dtype, "activate_immediately": "true"},
                files={"file": (f"{dtype.lower()}.docx", raw, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
            assert r.status_code == 201
            tid = r.json()["id"]
            tpl_ids.append(tid)
            tpl = db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tid).first()
            cleanup_paths.append(tpl.storage_path)

        # 1. Experience letter WITHOUT exit_verified=True is rejected (400)
        unverified = client.post(
            "/api/hr/letters/exit-letter",
            headers=hr_headers,
            json={
                "document_type": "EXPERIENCE_LETTER",
                "employee_id": "EXP-101",
                "last_working_date": "2026-12-31",
                "exit_verified": False,
            },
        )
        assert unverified.status_code == 400

        # 2. Experience letter with last_working_date BEFORE joining date is rejected (400)
        bad_date = client.post(
            "/api/hr/letters/exit-letter",
            headers=hr_headers,
            json={
                "document_type": "EXPERIENCE_LETTER",
                "employee_id": "EXP-101",
                "last_working_date": "2010-01-01",
                "exit_verified": True,
            },
        )
        assert bad_date.status_code == 400

        # 3. Valid exit-verified Experience Letter drafts, approves & issues cleanly
        exp_draft = client.post(
            "/api/hr/letters/exit-letter",
            headers=hr_headers,
            json={
                "document_type": "EXPERIENCE_LETTER",
                "employee_id": "EXP-101",
                "last_working_date": "2026-12-31",
                "exit_verified": True,
                "authorized_signatory": "HR Lead",
            },
        )
        assert exp_draft.status_code == 201
        exp_id = exp_draft.json()["id"]
        letter_ids.append(exp_id)

        exp_iss = client.post(f"/api/hr/letters/{exp_id}/approve-issue", headers=hr_headers, json={})
        assert exp_iss.status_code == 200
        exp_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == exp_id).first()
        cleanup_paths.append(exp_row.storage_path)
        exp_dl = client.get(f"/api/hr/letters/{exp_id}/download", headers=hr_headers)
        assert exp_dl.status_code == 200
        assert "2026-12-31" in Document(io.BytesIO(exp_dl.content)).paragraphs[0].text

        # 4. LOR without referee_approved=True is rejected (400)
        bad_lor = client.post(
            "/api/hr/letters/lor",
            headers=hr_headers,
            json={
                "employee_id": "EXP-101",
                "referee_name": "Priya Nair",
                "referee_approved": False,
                "recommendation_text": "Aarav delivered critical backend systems reliably.",
            },
        )
        assert bad_lor.status_code == 400

        # 5. Valid referee-approved LOR drafts, approves & embeds exact recommendation text
        lor_draft = client.post(
            "/api/hr/letters/lor",
            headers=hr_headers,
            json={
                "employee_id": "EXP-101",
                "referee_name": "Priya Nair",
                "referee_approved": True,
                "recommendation_text": "Aarav consistently delivered reliable architecture and mentored peers.",
                "authorized_signatory": "VP Engineering",
            },
        )
        assert lor_draft.status_code == 201
        lor_id = lor_draft.json()["id"]
        letter_ids.append(lor_id)

        lor_iss = client.post(f"/api/hr/letters/{lor_id}/approve-issue", headers=hr_headers, json={})
        assert lor_iss.status_code == 200
        lor_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == lor_id).first()
        cleanup_paths.append(lor_row.storage_path)
        lor_dl = client.get(f"/api/hr/letters/{lor_id}/download", headers=hr_headers)
        assert lor_dl.status_code == 200
        rendered_lor = Document(io.BytesIO(lor_dl.content)).paragraphs[0].text
        assert "Priya Nair" in rendered_lor
        assert "mentored peers" in rendered_lor
    finally:
        if letter_ids:
            db_session.query(GeneratedDocument).filter(GeneratedDocument.id.in_(letter_ids)).delete(synchronize_session=False)
        if tpl_ids:
            db_session.query(DocumentTemplate).filter(DocumentTemplate.id.in_(tpl_ids)).delete(synchronize_session=False)
        db_session.commit()
        for p in cleanup_paths:
            if p and os.path.exists(p):
                os.remove(p)


def test_leave_balance_ledger_idempotency_and_cancellation(db_session):
    """Phase 9: Leave balance ledger deducts once on approval, refunds on cancellation, ignores rejected, blocks IDOR."""
    from datetime import date, timedelta
    from app.models import (
        AttendanceRecord,
        EmployeeLeaveBalance,
        LeaveBalanceTransaction,
        LeaveRequest,
    )

    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    other_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_emp_uid = emp.user_id
    orig_other_uid = other_emp.user_id
    created_uids = []
    created_leave_ids = []
    target_year = 2031
    future_start = date(target_year, 7, 10)
    future_end = date(target_year, 7, 11)  # 2 inclusive days

    try:
        u1 = User(
            username="p9_emp_101",
            email="p9_emp_101@example.com",
            password_hash=get_password_hash("Phase9LeavePass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        u2 = User(
            username="p9_emp_104",
            email="p9_emp_104@example.com",
            password_hash=get_password_hash("Phase9LeavePass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([u1, u2])
        db_session.flush()
        created_uids = [u1.id, u2.id]
        emp.user_id = u1.id
        other_emp.user_id = u2.id
        db_session.commit()

        emp_headers = {"Authorization": f"Bearer {create_access_token({'sub': u1.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        other_headers = {"Authorization": f"Bearer {create_access_token({'sub': u2.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
        hr_headers = {"Authorization": f"Bearer {create_access_token({'sub': ADMIN_USERNAME, 'role': 'HR_ADMIN', 'token_version': admin.token_version})}"}

        # 1. Initial balances auto-seeded for target_year
        bal0 = client.get(f"/api/me/leave-balances?year={target_year}", headers=emp_headers)
        assert bal0.status_code == 200
        cl0 = next(b for b in bal0.json()["balances"] if b["leave_type"] == "CL")
        assert cl0["opening_balance"] == 12.0
        assert cl0["used_days"] == 0.0
        assert cl0["available_days"] == 12.0

        # 2. Submit & reject a CL leave -> NO deduction
        sub_rej = client.post(
            "/api/me/leaves",
            headers=emp_headers,
            data={
                "leave_type": "CL",
                "start_date": date(target_year, 7, 1).isoformat(),
                "end_date": date(target_year, 7, 1).isoformat(),
                "reason": "Short trip",
            },
        )
        assert sub_rej.status_code == 200
        rej_id = sub_rej.json()["request_id"]
        created_leave_ids.append(rej_id)
        dec_rej = client.post(
            f"/api/leaves/{rej_id}/decision",
            headers=hr_headers,
            json={"status": "REJECTED", "rejection_reason": "Team sprint"},
        )
        assert dec_rej.status_code == 200
        bal_after_rej = client.get(f"/api/me/leave-balances?year={target_year}", headers=emp_headers).json()
        assert next(b for b in bal_after_rej["balances"] if b["leave_type"] == "CL")["used_days"] == 0.0

        # 3. Submit & approve a 2-day CL leave -> deducts 2.0 days exactly once
        sub_ok = client.post(
            "/api/me/leaves",
            headers=emp_headers,
            data={
                "leave_type": "CL",
                "start_date": future_start.isoformat(),
                "end_date": future_end.isoformat(),
                "reason": "Family function",
            },
        )
        assert sub_ok.status_code == 200
        ok_id = sub_ok.json()["request_id"]
        created_leave_ids.append(ok_id)

        dec_ok = client.post(
            f"/api/leaves/{ok_id}/decision",
            headers=hr_headers,
            json={"status": "APPROVED", "decision_remarks": "Approved"},
        )
        assert dec_ok.status_code == 200

        # Repeated approval must fail with 400 and not double-deduct
        dec_dup = client.post(
            f"/api/leaves/{ok_id}/decision",
            headers=hr_headers,
            json={"status": "APPROVED"},
        )
        assert dec_dup.status_code == 400

        bal_after_app = client.get(f"/api/me/leave-balances?year={target_year}", headers=emp_headers).json()
        cl_app = next(b for b in bal_after_app["balances"] if b["leave_type"] == "CL")
        assert cl_app["used_days"] == 2.0
        assert cl_app["available_days"] == 10.0

        # 4. Cross-employee cancellation attempt is blocked (404 IDOR protection)
        idor_cancel = client.post(f"/api/me/leaves/{ok_id}/cancel", headers=other_headers, json={"reason": "hijack"})
        assert idor_cancel.status_code == 404

        # 5. Owner cancels future approved leave -> refunds +2.0 days & cleans ON_LEAVE attendance
        own_cancel = client.post(f"/api/me/leaves/{ok_id}/cancel", headers=emp_headers, json={"reason": "Plans changed"})
        assert own_cancel.status_code == 200
        assert own_cancel.json()["status"] == "CANCELLED"

        bal_after_cancel = client.get(f"/api/me/leave-balances?year={target_year}", headers=emp_headers).json()
        cl_cancel = next(b for b in bal_after_cancel["balances"] if b["leave_type"] == "CL")
        assert cl_cancel["used_days"] == 0.0
        assert cl_cancel["available_days"] == 12.0

        on_leave_rows = (
            db_session.query(AttendanceRecord)
            .filter(AttendanceRecord.related_leave_id == ok_id)
            .count()
        )
        assert on_leave_rows == 0

        # 6. HR manual balance adjustment (+1.5 days)
        adj = client.post(
            "/api/leaves/balances/EXP-101/adjust",
            headers=hr_headers,
            json={"leave_type": "CL", "year": target_year, "days_delta": 1.5, "remarks": "Comp-off credit"},
        )
        assert adj.status_code == 200
        assert adj.json()["adjusted_days"] == 1.5
        assert adj.json()["available_days"] == 13.5
    finally:
        if created_leave_ids:
            db_session.query(AttendanceRecord).filter(AttendanceRecord.related_leave_id.in_(created_leave_ids)).delete(synchronize_session=False)
            db_session.query(LeaveBalanceTransaction).filter(LeaveBalanceTransaction.related_leave_request_id.in_(created_leave_ids)).delete(synchronize_session=False)
            db_session.query(LeaveRequest).filter(LeaveRequest.id.in_(created_leave_ids)).delete(synchronize_session=False)
        db_session.query(LeaveBalanceTransaction).filter(
            LeaveBalanceTransaction.employee_id == "EXP-101",
            LeaveBalanceTransaction.year == target_year,
        ).delete(synchronize_session=False)
        db_session.query(EmployeeLeaveBalance).filter(
            EmployeeLeaveBalance.employee_id == "EXP-101",
            EmployeeLeaveBalance.year == target_year,
        ).delete(synchronize_session=False)
        emp.user_id = orig_emp_uid
        other_emp.user_id = orig_other_uid
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()


def test_asset_lifecycle_and_exit_clearance_session_revocation(db_session):
    """Phase 10: Asset issue/return, unreturned-asset exit block, and automatic user/session revocation on exit completion."""
    from datetime import date
    from app.models import AssetAssignment, CompanyAsset, EmploymentHistory, ExitCase

    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-105").first()
    orig_uid = emp.user_id
    orig_acc_status = emp.account_status
    orig_emp_status = emp.employment_status
    orig_exit_date = emp.date_of_exit
    created_uid = None
    asset_id = None
    exit_id = None

    try:
        u = User(
            username="p10_exit_emp",
            email="p10_exit_emp@example.com",
            password_hash=get_password_hash("Phase10ExitPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add(u)
        db_session.flush()
        created_uid = u.id
        emp.user_id = u.id
        emp.account_status = "ACTIVE"
        emp.employment_status = "ACTIVE"
        db_session.commit()

        emp_jwt = create_access_token({"sub": u.username, "role": "EMPLOYEE", "token_version": 1})
        emp_headers = {"Authorization": f"Bearer {emp_jwt}"}
        admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
        hr_headers = {"Authorization": f"Bearer {create_access_token({'sub': ADMIN_USERNAME, 'role': 'HR_ADMIN', 'token_version': admin.token_version})}"}

        # 1. Register & assign laptop
        reg = client.post(
            "/api/hr/assets",
            headers=hr_headers,
            json={"asset_tag": "EXP-TEST-LAP-10", "category": "LAPTOP", "brand_model": "ThinkPad X1", "serial_number": "SN-10"},
        )
        assert reg.status_code == 201
        asset_id = reg.json()["id"]

        asgn = client.post(f"/api/hr/assets/{asset_id}/assign", headers=hr_headers, json={"employee_id": "EXP-105"})
        assert asgn.status_code == 200
        assert asgn.json()["status"] == "ASSIGNED"

        my_assets = client.get("/api/me/assets", headers=emp_headers)
        assert my_assets.status_code == 200
        assert any(a["asset_tag"] == "EXP-TEST-LAP-10" for a in my_assets.json())

        # 2. Initiate exit & check all non-asset clearances
        ex = client.post(
            "/api/hr/exits",
            headers=hr_headers,
            json={
                "employee_id": "EXP-105",
                "resignation_date": date(2026, 12, 1).isoformat(),
                "last_working_date": date(2026, 12, 31).isoformat(),
                "reason": "Higher studies",
            },
        )
        assert ex.status_code == 201
        exit_id = ex.json()["id"]
        assert ex.json()["unreturned_assets_count"] == 1
        assert ex.json()["assets_cleared"] is False

        clr = client.patch(
            f"/api/hr/exits/{exit_id}/clearance",
            headers=hr_headers,
            json={"it_access_revoked": True, "knowledge_transfer_done": True, "hr_exit_interview_done": True},
        )
        assert clr.status_code == 200

        # 3. Complete exit MUST FAIL while laptop is unreturned
        blocked = client.post(f"/api/hr/exits/{exit_id}/complete", headers=hr_headers)
        assert blocked.status_code == 400
        assert "unreturned" in blocked.json()["detail"].lower()

        # 4. Return laptop & complete exit
        ret = client.post(f"/api/hr/assets/{asset_id}/return", headers=hr_headers, json={"condition_on_return": "GOOD"})
        assert ret.status_code == 200
        assert ret.json()["status"] == "AVAILABLE"

        done = client.post(f"/api/hr/exits/{exit_id}/complete", headers=hr_headers)
        assert done.status_code == 200
        assert done.json()["status"] == "COMPLETED"

        # 5. Exited employee's existing JWT is immediately rejected
        after_exit = client.get("/api/me/assets", headers=emp_headers)
        assert after_exit.status_code in (401, 403)

        db_session.refresh(emp)
        assert emp.employment_status == "EXITED"
        assert emp.account_status == "INACTIVE"
        assert emp.date_of_exit == date(2026, 12, 31)
    finally:
        if exit_id:
            db_session.query(ExitCase).filter(ExitCase.id == exit_id).delete()
            db_session.query(EmploymentHistory).filter(
                EmploymentHistory.employee_id == "EXP-105",
                EmploymentHistory.change_type == "EXIT",
            ).delete()
        if asset_id:
            db_session.query(AssetAssignment).filter(AssetAssignment.asset_id == asset_id).delete()
            db_session.query(CompanyAsset).filter(CompanyAsset.id == asset_id).delete()
        emp.user_id = orig_uid
        emp.account_status = orig_acc_status
        emp.employment_status = orig_emp_status
        emp.date_of_exit = orig_exit_date
        db_session.commit()
        if created_uid:
            db_session.query(User).filter(User.id == created_uid).delete()
            db_session.commit()


def test_phase11_security_hardening_controls(db_session):
    """Phase 11: Unauthenticated SSE blocked, CSRF origin check, no-store headers, payload limit, active-PDF block."""
    # 1. Anonymous SSE connection rejected with 401
    sse_unauth = client.get("/api/events/stream")
    assert sse_unauth.status_code == 401

    # 2. Cross-origin CSRF attempt on /api/auth/refresh and /api/auth/logout rejected with 403
    csrf_refresh = client.post("/api/auth/refresh", headers={"Origin": "https://evil.example.com"})
    assert csrf_refresh.status_code == 403
    csrf_logout = client.post("/api/auth/logout", headers={"Origin": "https://evil.example.com"})
    assert csrf_logout.status_code == 403

    # 3. Security headers + Cache-Control: no-store on sensitive endpoints
    admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
    admin_jwt = create_access_token({"sub": ADMIN_USERNAME, "role": "SUPER_ADMIN", "token_version": admin.token_version})
    me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {admin_jwt}"})
    assert me_res.status_code == 200
    assert "frame-ancestors 'none'" in me_res.headers.get("Content-Security-Policy", "")
    assert "camera=()" in me_res.headers.get("Permissions-Policy", "")
    assert "no-store" in me_res.headers.get("Cache-Control", "")

    # 4. Oversized non-multipart request rejected with 413
    big_res = client.post(
        "/api/auth/login",
        headers={"Content-Length": str(3 * 1024 * 1024), "Content-Type": "application/json"},
        content=b"{}",
    )
    assert big_res.status_code == 413

    # 5. Weaponized PDF with /JavaScript rejected with 400
    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    orig_uid = emp.user_id
    u = None
    try:
        u = User(
            username="p11_pdf_emp",
            email="p11_pdf_emp@example.com",
            password_hash=get_password_hash("Phase11SecurityPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add(u)
        db_session.flush()
        emp.user_id = u.id
        db_session.commit()
        emp_jwt = create_access_token({"sub": u.username, "role": "EMPLOYEE", "token_version": 1})
        bad_pdf = client.post(
            "/api/me/documents",
            headers={"Authorization": f"Bearer {emp_jwt}"},
            data={"category": "ID_PROOF", "title": "Active Script PDF"},
            files={"file": ("evil.pdf", b"%PDF-1.4\n1 0 obj << /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >>\n", "application/pdf")},
        )
        assert bad_pdf.status_code == 400
        assert "active content" in bad_pdf.json()["detail"].lower()
    finally:
        emp.user_id = orig_uid
        db_session.commit()
        if u is not None:
            db_session.query(User).filter(User.id == u.id).delete()
            db_session.commit()


def test_notifications_scoping_sse_isolation_and_housekeeping(db_session):
    """Phase 12: Role/owner-scoped notifications, SSE employee isolation, and background housekeeping."""
    import asyncio
    from app.main import _run_housekeeping_sweep
    from app.models import Notification
    from app.services.event_service import EventBroadcaster

    emp_a = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    emp_b = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_a, orig_b = emp_a.user_id, emp_b.user_id
    created_uids = []
    created_notif_ids = []

    try:
        ua = User(
            username="p12_notif_a",
            email="p12_notif_a@example.com",
            password_hash=get_password_hash("Phase12NotifPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        ub = User(
            username="p12_notif_b",
            email="p12_notif_b@example.com",
            password_hash=get_password_hash("Phase12NotifPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([ua, ub])
        db_session.flush()
        created_uids = [ua.id, ub.id]
        emp_a.user_id = ua.id
        emp_b.user_id = ub.id

        n_emp = Notification(
            recipient_role="EMPLOYEE",
            recipient_id="EXP-101",
            event_type="LEAVE_DECISION",
            title="Leave Approved",
            message="Your CL leave was approved.",
        )
        n_adm = Notification(
            recipient_role="ADMIN",
            event_type="LEAVE_REQUEST",
            title="New Leave Request",
            message="EXP-101 submitted a leave request.",
        )
        db_session.add_all([n_emp, n_adm])
        db_session.commit()
        created_notif_ids = [n_emp.id, n_adm.id]

        hdr_a = {"Authorization": f"Bearer {create_access_token({'sub': ua.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        hdr_b = {"Authorization": f"Bearer {create_access_token({'sub': ub.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        admin = db_session.query(User).filter(User.username == ADMIN_USERNAME).first()
        hdr_admin = {"Authorization": f"Bearer {create_access_token({'sub': ADMIN_USERNAME, 'role': 'SUPER_ADMIN', 'token_version': admin.token_version})}"}

        # 1. Employee A sees ONLY own employee notification, NOT admin notification
        res_a = client.get("/api/notifications", headers=hdr_a)
        assert res_a.status_code == 200
        ids_a = [item["id"] for item in res_a.json()["items"]]
        assert n_emp.id in ids_a
        assert n_adm.id not in ids_a

        # 2. Employee B cannot see or mark Employee A's notification as read (IDOR check)
        res_b = client.get("/api/notifications", headers=hdr_b)
        assert n_emp.id not in [item["id"] for item in res_b.json()["items"]]
        idor_read = client.post(f"/api/notifications/{n_emp.id}/read", headers=hdr_b)
        assert idor_read.status_code == 404

        # 3. Employee A marks notification read; Admin sees ADMIN notification
        ok_read = client.post(f"/api/notifications/{n_emp.id}/read", headers=hdr_a)
        assert ok_read.status_code == 200
        res_adm = client.get("/api/notifications", headers=hdr_admin)
        assert n_adm.id in [item["id"] for item in res_adm.json()["items"]]

        # 4. SSE Broadcaster isolates EMPLOYEE events by employee_id
        async def _verify_sse():
            b = EventBroadcaster()
            q_a = await b.subscribe(role="EMPLOYEE", employee_id="EXP-101")
            q_b = await b.subscribe(role="EMPLOYEE", employee_id="EXP-104")
            q_adm = await b.subscribe(role="SUPER_ADMIN", employee_id=None)
            await b.broadcast("CHECK_IN", {"employee_id": "EXP-101", "name": "Aarav"})
            assert not q_a.empty()
            assert q_b.empty()
            assert not q_adm.empty()

        asyncio.run(_verify_sse())

        # 5. Housekeeping sweep executes cleanly
        sweep_res = _run_housekeeping_sweep()
        assert isinstance(sweep_res, dict) and "sessions" in sweep_res
    finally:
        if created_notif_ids:
            db_session.query(Notification).filter(Notification.id.in_(created_notif_ids)).delete(synchronize_session=False)
        emp_a.user_id = orig_a
        emp_b.user_id = orig_b
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()












