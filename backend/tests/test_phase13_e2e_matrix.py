"""Phase 13: Comprehensive Cross-Module Functional, Security & RBAC Regression Matrix."""
from datetime import date
from fastapi.testclient import TestClient

from app.auth import create_access_token, get_password_hash
from app.database import Base
from app.main import app
from app.models import (
    Application,
    AssetAssignment,
    Candidate,
    CompanyAsset,
    Employee,
    EmploymentHistory,
    ExitCase,
    JobOpening,
    OnboardingTask,
    PasswordResetToken,
    User,
    UserSession,
)

client = TestClient(app)


def test_payroll_scope_exclusion_verified():
    """Verify payroll, payslips, and bank salary transfer routes remain explicitly excluded."""
    paths = [getattr(r, "path", "").lower() for r in app.routes]
    for forbidden in ("payroll", "payslip", "salary-transfer", "bank-transfer"):
        assert not any(forbidden in p for p in paths), f"Forbidden scope route found: {forbidden}"


def test_all_orm_tables_registered_and_alembic_head():
    """Verify all expected HRMS tables are registered in SQLAlchemy metadata and Alembic head is 0009."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    import os

    expected = {
        "users", "employees", "attendance_records", "leave_requests", "attendance_attachments",
        "departments", "work_schedules", "holidays", "notifications", "audit_logs",
        "auth_throttle_state", "user_sessions", "password_reset_tokens",
        "roles", "permissions", "role_permissions", "user_role_assignments",
        "employee_profile_details", "employee_emergency_contacts", "employee_education_records",
        "employee_previous_employment", "employment_history", "employee_documents",
        "job_openings", "candidates", "applications", "interviews", "onboarding_tasks",
        "document_templates", "generated_documents",
        "leave_policies", "employee_leave_balances", "leave_balance_transactions",
        "company_assets", "asset_assignments", "exit_cases",
    }
    missing = expected - set(Base.metadata.tables.keys())
    assert not missing, f"Missing ORM tables: {missing}"

    ini_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    script = ScriptDirectory.from_config(Config(ini_path))
    assert script.get_current_head() == "0011_doc_mgmt_pdf_automation"


def test_five_role_permission_matrix_across_hrms_modules(db_session):
    """Verify exact 5-role RBAC enforcement across HR Assets, Exits, Recruitment, Policies, Users, and Audit Logs."""
    created_uids = []
    roles = ["SUPER_ADMIN", "HR_ADMIN", "MANAGER", "EMPLOYEE", "AUDITOR"]
    headers = {}

    try:
        for role in roles:
            uname = f"p13_matrix_{role.lower()}"
            u = User(
                username=uname,
                email=f"{uname}@example.com",
                password_hash=get_password_hash("Phase13MatrixPass2026!"),
                role=role,
                account_status="ACTIVE",
                token_version=1,
            )
            db_session.add(u)
            db_session.flush()
            created_uids.append(u.id)
            tok = create_access_token({"sub": uname, "role": role, "token_version": 1})
            headers[role] = {"Authorization": f"Bearer {tok}"}
        db_session.commit()

        # GET /api/hr/assets (requires employee.read.all): SUPER_ADMIN, HR_ADMIN, AUDITOR allowed; MANAGER, EMPLOYEE denied
        assert client.get("/api/hr/assets", headers=headers["SUPER_ADMIN"]).status_code == 200
        assert client.get("/api/hr/assets", headers=headers["HR_ADMIN"]).status_code == 200
        assert client.get("/api/hr/assets", headers=headers["AUDITOR"]).status_code == 200
        assert client.get("/api/hr/assets", headers=headers["MANAGER"]).status_code == 403
        assert client.get("/api/hr/assets", headers=headers["EMPLOYEE"]).status_code == 403

        # POST /api/hr/assets (requires employee.write): AUDITOR, MANAGER, EMPLOYEE strictly blocked (403)
        asset_payload = {"asset_tag": "P13-DENIED-01", "category": "LAPTOP", "brand_model": "ShouldFail"}
        for denied_role in ("AUDITOR", "MANAGER", "EMPLOYEE"):
            assert client.post("/api/hr/assets", headers=headers[denied_role], json=asset_payload).status_code == 403

        # GET /api/users (requires user.read): SUPER_ADMIN, HR_ADMIN, AUDITOR allowed; MANAGER, EMPLOYEE denied
        assert client.get("/api/users", headers=headers["SUPER_ADMIN"]).status_code == 200
        assert client.get("/api/users", headers=headers["HR_ADMIN"]).status_code == 200
        assert client.get("/api/users", headers=headers["AUDITOR"]).status_code == 200
        assert client.get("/api/users", headers=headers["MANAGER"]).status_code == 403
        assert client.get("/api/users", headers=headers["EMPLOYEE"]).status_code == 403

        # GET /api/leaves/policies (requires leave.approve): SUPER_ADMIN, HR_ADMIN, MANAGER allowed; EMPLOYEE, AUDITOR denied
        assert client.get("/api/leaves/policies", headers=headers["SUPER_ADMIN"]).status_code == 200
        assert client.get("/api/leaves/policies", headers=headers["HR_ADMIN"]).status_code == 200
        assert client.get("/api/leaves/policies", headers=headers["MANAGER"]).status_code == 200
        assert client.get("/api/leaves/policies", headers=headers["EMPLOYEE"]).status_code == 403
        assert client.get("/api/leaves/policies", headers=headers["AUDITOR"]).status_code == 403
    finally:
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()


def test_cross_module_employee_lifecycle_regression(db_session):
    """End-to-end lifecycle: Hire -> Provision -> One-Time Login -> Set Password -> Asset -> Exit Block -> Return -> Exit Revoke."""
    hr_user = User(
        username="p13_lifecycle_hr",
        email="p13_lifecycle_hr@example.com",
        password_hash=get_password_hash("Phase13LifecycleHR2026!"),
        role="HR_ADMIN",
        account_status="ACTIVE",
        token_version=1,
    )
    db_session.add(hr_user)
    db_session.commit()
    hr_headers = {"Authorization": f"Bearer {create_access_token({'sub': hr_user.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}

    job_id = cand_id = app_id = asset_id = exit_id = None
    emp_id = "EXP-P13-999"
    emp_user_id = None

    try:
        # 1. Recruitment -> Hire
        j = client.post("/api/hr/jobs", headers=hr_headers, json={"title": "QA Engineer", "department": "Engineering", "employment_type": "FULL_TIME", "vacancies": 1})
        assert j.status_code == 201
        job_id = j.json()["id"]

        c = client.post("/api/hr/candidates", headers=hr_headers, json={"full_name": "Neha QA", "email": "neha.p13@example.com", "candidate_type": "EMPLOYEE"})
        assert c.status_code == 201
        cand_id = c.json()["id"]

        a = client.post("/api/hr/applications", headers=hr_headers, json={"job_opening_id": job_id, "candidate_id": cand_id})
        assert a.status_code == 201
        app_id = a.json()["id"]

        assert client.patch(f"/api/hr/applications/{app_id}/stage", headers=hr_headers, json={"stage": "OFFERED"}).status_code == 200

        h = client.post(
            f"/api/hr/applications/{app_id}/convert-to-employee",
            headers=hr_headers,
            json={
                "employee_id": emp_id,
                "employee_number": "99913",
                "work_email": "neha.p13@example.com",
                "designation": "QA Engineer",
                "date_of_joining": date(2026, 1, 15).isoformat(),
            },
        )
        assert h.status_code == 201

        # 2. Provision user -> One-time token login -> Mandatory password creation
        prov = client.post(f"/api/users/provision-employee/{emp_id}", headers=hr_headers)
        assert prov.status_code == 201
        ott = prov.json()["dev_activation_token"]
        emp_user_id = prov.json()["user_id"]

        login1 = client.post("/api/auth/login", data={"username": "neha.p13@example.com", "password": ott})
        assert login1.status_code == 200
        assert login1.json()["must_change_password"] is True
        emp_hdr = {"Authorization": f"Bearer {login1.json()['access_token']}"}

        set_pw = client.post(
            "/api/auth/set-initial-password",
            headers=emp_hdr,
            json={"new_password": "NehaStrongPassword2026!", "confirm_password": "NehaStrongPassword2026!"},
        )
        assert set_pw.status_code == 200
        emp_hdr2 = {"Authorization": f"Bearer {set_pw.json()['access_token']}"}

        # 3. Assign laptop, initiate exit, verify asset return gate, then complete exit & verify JWT revocation
        reg_asset = client.post("/api/hr/assets", headers=hr_headers, json={"asset_tag": "P13-LAP-999", "category": "LAPTOP", "brand_model": "Dell Latitude"})
        assert reg_asset.status_code == 201
        asset_id = reg_asset.json()["id"]

        assert client.post(f"/api/hr/assets/{asset_id}/assign", headers=hr_headers, json={"employee_id": emp_id}).status_code == 200

        ex = client.post(
            "/api/hr/exits",
            headers=hr_headers,
            json={"employee_id": emp_id, "resignation_date": "2026-11-01", "last_working_date": "2026-11-30", "reason": "Relocation"},
        )
        assert ex.status_code == 201
        exit_id = ex.json()["id"]

        assert client.patch(
            f"/api/hr/exits/{exit_id}/clearance",
            headers=hr_headers,
            json={"it_access_revoked": True, "knowledge_transfer_done": True, "hr_exit_interview_done": True},
        ).status_code == 200

        # Blocked until laptop returned
        assert client.post(f"/api/hr/exits/{exit_id}/complete", headers=hr_headers).status_code == 400
        assert client.post(f"/api/hr/assets/{asset_id}/return", headers=hr_headers, json={}).status_code == 200
        assert client.post(f"/api/hr/exits/{exit_id}/complete", headers=hr_headers).status_code == 200

        # Employee's JWT is immediately invalid after exit completion
        assert client.get("/api/me/dashboard", headers=emp_hdr2).status_code in (401, 403)
    finally:
        if exit_id:
            db_session.query(ExitCase).filter(ExitCase.id == exit_id).delete()
        if asset_id:
            db_session.query(AssetAssignment).filter(AssetAssignment.asset_id == asset_id).delete()
            db_session.query(CompanyAsset).filter(CompanyAsset.id == asset_id).delete()
        db_session.query(OnboardingTask).filter(OnboardingTask.employee_id == emp_id).delete()
        db_session.query(EmploymentHistory).filter(EmploymentHistory.employee_id == emp_id).delete()
        db_session.query(Employee).filter(Employee.employee_id == emp_id).delete()
        if emp_user_id:
            db_session.query(PasswordResetToken).filter(PasswordResetToken.user_id == emp_user_id).delete()
            db_session.query(UserSession).filter(UserSession.user_id == emp_user_id).delete()
            db_session.query(User).filter(User.id == emp_user_id).delete()
        if app_id:
            db_session.query(Application).filter(Application.id == app_id).delete()
        if cand_id:
            db_session.query(Candidate).filter(Candidate.id == cand_id).delete()
        if job_id:
            db_session.query(JobOpening).filter(JobOpening.id == job_id).delete()
        db_session.query(User).filter(User.id == hr_user.id).delete()
        db_session.commit()


def test_hr_compliance_tracker_shows_profile_and_document_verification(db_session):
    """Verify HR/Super Admin compliance tracker reflects employee profile updates, pending docs, and VERIFIED status."""
    import os
    from app.models import EmployeeDocument, EmployeeProfileDetail

    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    orig_uid = emp.user_id
    u = hr = None
    doc_id = None
    doc_path = None

    try:
        u = User(
            username="tracker_emp_101",
            email="tracker_emp_101@example.com",
            password_hash=get_password_hash("TrackerEmpPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        hr = User(
            username="tracker_hr_admin",
            email="tracker_hr_admin@example.com",
            password_hash=get_password_hash("TrackerHrPass2026!"),
            role="HR_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([u, hr])
        db_session.flush()
        emp.user_id = u.id
        db_session.commit()

        emp_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        hr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': hr.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}

        # Employee updates profile & uploads EDUCATION doc
        assert client.patch(
            "/api/me/profile",
            headers=emp_hdr,
            json={"phone_number": "9876543210", "personal_email": "aarav.personal@example.com", "current_address": "Pune"},
        ).status_code == 200

        up = client.post(
            "/api/me/documents",
            headers=emp_hdr,
            data={"category": "EDUCATION", "title": "10th Marksheet"},
            files={"file": ("10th.pdf", b"%PDF-1.4 valid marksheet", "application/pdf")},
        )
        assert up.status_code == 201
        doc_id = up.json()["id"]
        doc_row = db_session.query(EmployeeDocument).filter(EmployeeDocument.id == doc_id).first()
        doc_path = doc_row.storage_path

        # HR Compliance Tracker immediately surfaces updated profile + PENDING doc
        tr1 = client.get("/api/hr/compliance-tracker", headers=hr_hdr)
        assert tr1.status_code == 200
        emp_row1 = next(r for r in tr1.json()["employees"] if r["employee_id"] == "EXP-101")
        assert emp_row1["profile_complete"] is True
        assert emp_row1["profile_details"]["phone_number"] == "9876543210"
        assert emp_row1["docs_pending"] == 1
        assert emp_row1["overall_status"] == "PENDING_REVIEW"

        # HR verifies the document -> tracker updates to VERIFIED & employee sees VERIFIED
        ver = client.post(f"/api/hr/documents/{doc_id}/verify", headers=hr_hdr, json={"status": "VERIFIED"})
        assert ver.status_code == 200
        assert ver.json()["verification_status"] == "VERIFIED"

        tr2 = client.get("/api/hr/compliance-tracker", headers=hr_hdr)
        emp_row2 = next(r for r in tr2.json()["employees"] if r["employee_id"] == "EXP-101")
        assert emp_row2["docs_pending"] == 0
        assert emp_row2["docs_verified"] >= 1
    finally:
        if doc_id:
            db_session.query(EmployeeDocument).filter(EmployeeDocument.id == doc_id).delete()
        db_session.query(EmployeeProfileDetail).filter(EmployeeProfileDetail.employee_id == "EXP-101").delete()
        emp.user_id = orig_uid
        db_session.commit()
        if u:
            db_session.query(User).filter(User.id == u.id).delete()
        if hr:
            db_session.query(User).filter(User.id == hr.id).delete()
        db_session.commit()
        if doc_path and os.path.exists(doc_path):
            os.remove(doc_path)


def test_manager_dashboard_attendance_and_leave_approval_access(db_session):
    """Verify MANAGER can load Overview KPIs, Attendance, Employees, Individual Dashboard, and Leave Approval/Rejection."""
    mgr = None
    try:
        mgr = User(
            username="mgr_ui_access_test",
            email="mgr_ui_access_test@example.com",
            password_hash=get_password_hash("ManagerAccessPass2026!"),
            role="MANAGER",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add(mgr)
        db_session.commit()
        hdr = {"Authorization": f"Bearer {create_access_token({'sub': mgr.username, 'role': 'MANAGER', 'token_version': 1})}"}

        assert client.get("/api/analytics/kpis", headers=hdr).status_code == 200
        assert client.get("/api/analytics/trends", headers=hdr).status_code == 200
        assert client.get("/api/attendance/records", headers=hdr).status_code == 200
        assert client.get("/api/employees", headers=hdr).status_code == 200
        assert client.get("/api/employees/EXP-101/dashboard", headers=hdr).status_code == 200
        assert client.get("/api/leaves", headers=hdr).status_code == 200
        # Manager still blocked from admin-only audit logs and employee creation
        assert client.get("/api/analytics/audit-logs", headers=hdr).status_code == 403
        assert client.post("/api/employees", headers=hdr, json={}).status_code == 403
    finally:
        if mgr:
            db_session.query(User).filter(User.id == mgr.id).delete()
            db_session.commit()


def test_manager_and_hr_leaves_require_super_admin_approval(db_session):
    """Governance: Leaves submitted by MANAGER or HR_ADMIN can ONLY be approved/rejected by SUPER_ADMIN."""
    from app.models import AttendanceRecord, EmployeeLeaveBalance, LeaveBalanceTransaction, LeaveRequest

    mgr_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    hr_emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_mgr_uid, orig_hr_uid = mgr_emp.user_id, hr_emp.user_id
    created_uids = []
    leave_ids = []

    try:
        u_mgr = User(
            username="gov_mgr_101",
            email="gov_mgr_101@example.com",
            password_hash=get_password_hash("GovMgrLeavePass2026!"),
            role="MANAGER",
            account_status="ACTIVE",
            token_version=1,
        )
        u_hr = User(
            username="gov_hr_104",
            email="gov_hr_104@example.com",
            password_hash=get_password_hash("GovHrLeavePass2026!"),
            role="HR_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        u_sa = User(
            username="gov_sa_approver",
            email="gov_sa_approver@example.com",
            password_hash=get_password_hash("GovSuperAdminPass2026!"),
            role="SUPER_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([u_mgr, u_hr, u_sa])
        db_session.flush()
        created_uids = [u_mgr.id, u_hr.id, u_sa.id]
        mgr_emp.user_id = u_mgr.id
        hr_emp.user_id = u_hr.id
        db_session.commit()

        mgr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_mgr.username, 'role': 'MANAGER', 'token_version': 1})}"}
        hr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_hr.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}
        sa_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_sa.username, 'role': 'SUPER_ADMIN', 'token_version': 1})}"}

        # 1. Manager submits CL leave
        m_sub = client.post(
            "/api/me/leaves",
            headers=mgr_hdr,
            data={"leave_type": "CL", "start_date": "2032-08-10", "end_date": "2032-08-10", "reason": "Personal"},
        )
        assert m_sub.status_code == 200
        m_leave_id = m_sub.json()["request_id"]
        leave_ids.append(m_leave_id)

        # 2. HR Admin submits CL leave
        h_sub = client.post(
            "/api/me/leaves",
            headers=hr_hdr,
            data={"leave_type": "CL", "start_date": "2032-08-12", "end_date": "2032-08-12", "reason": "Family"},
        )
        assert h_sub.status_code == 200
        h_leave_id = h_sub.json()["request_id"]
        leave_ids.append(h_leave_id)

        # 3. Neither Manager nor HR Admin can approve Manager's or HR Admin's leave (403)
        assert client.post(f"/api/leaves/{m_leave_id}/decision", headers=mgr_hdr, json={"status": "APPROVED"}).status_code == 403
        assert client.post(f"/api/leaves/{m_leave_id}/decision", headers=hr_hdr, json={"status": "APPROVED"}).status_code == 403
        assert client.post(f"/api/leaves/{h_leave_id}/decision", headers=hr_hdr, json={"status": "APPROVED"}).status_code == 403
        assert client.post(f"/api/leaves/{h_leave_id}/decision", headers=mgr_hdr, json={"status": "APPROVED"}).status_code == 403

        # 4. List endpoint flags requires_super_admin_approval=True & can_decide=False for HR/Manager
        hr_list = client.get("/api/leaves", headers=hr_hdr).json()
        m_row = next(r for r in hr_list if r["id"] == m_leave_id)
        assert m_row["requires_super_admin_approval"] is True
        assert m_row["can_decide"] is False

        # 5. Super Admin CAN approve both
        assert client.post(f"/api/leaves/{m_leave_id}/decision", headers=sa_hdr, json={"status": "APPROVED"}).status_code == 200
        assert client.post(f"/api/leaves/{h_leave_id}/decision", headers=sa_hdr, json={"status": "APPROVED"}).status_code == 200
    finally:
        if leave_ids:
            db_session.query(AttendanceRecord).filter(AttendanceRecord.related_leave_id.in_(leave_ids)).delete(synchronize_session=False)
            db_session.query(LeaveBalanceTransaction).filter(LeaveBalanceTransaction.related_leave_request_id.in_(leave_ids)).delete(synchronize_session=False)
            db_session.query(LeaveRequest).filter(LeaveRequest.id.in_(leave_ids)).delete(synchronize_session=False)
        db_session.query(LeaveBalanceTransaction).filter(LeaveBalanceTransaction.year == 2032).delete(synchronize_session=False)
        db_session.query(EmployeeLeaveBalance).filter(EmployeeLeaveBalance.year == 2032).delete(synchronize_session=False)
        mgr_emp.user_id = orig_mgr_uid
        hr_emp.user_id = orig_hr_uid
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()


def test_hr_reminders_custom_and_broadcast_notifications(db_session):
    """Verify HR/Super Admin can send incomplete-profile reminders, single custom notifications, and all-employee broadcasts."""
    from app.models import Notification

    emp_a = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    emp_b = db_session.query(Employee).filter(Employee.employee_id == "EXP-104").first()
    orig_a, orig_b = emp_a.user_id, emp_b.user_id
    created_uids = []

    try:
        u_hr = User(
            username="notif_sender_hr",
            email="notif_sender_hr@example.com",
            password_hash=get_password_hash("NotifSenderHR2026!"),
            role="HR_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        u_a = User(
            username="notif_recv_a",
            email="notif_recv_a@example.com",
            password_hash=get_password_hash("NotifRecvA2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        u_b = User(
            username="notif_recv_b",
            email="notif_recv_b@example.com",
            password_hash=get_password_hash("NotifRecvB2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([u_hr, u_a, u_b])
        db_session.flush()
        created_uids = [u_hr.id, u_a.id, u_b.id]
        emp_a.user_id = u_a.id
        emp_b.user_id = u_b.id
        db_session.commit()

        hr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_hr.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}
        a_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_a.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        b_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_b.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}

        # Employee cannot send reminders or broadcasts (403)
        assert client.post("/api/notifications/remind-incomplete", headers=a_hdr).status_code == 403
        assert client.post("/api/notifications/send", headers=a_hdr, json={"target_mode": "ALL", "title": "Hi", "message": "No"}).status_code == 403

        # 1. Remind all incomplete employees
        rem = client.post("/api/notifications/remind-incomplete", headers=hr_hdr)
        assert rem.status_code == 200
        assert rem.json()["sent_count"] >= 2
        assert "EXP-101" in rem.json()["employee_ids"]

        # 2. Send custom notification ONLY to EXP-101
        cust = client.post(
            "/api/notifications/send",
            headers=hr_hdr,
            json={"target_mode": "SINGLE", "employee_id": "EXP-101", "title": "Private HR Note", "message": "Please meet HR at 4 PM."},
        )
        assert cust.status_code == 200
        assert cust.json()["sent_count"] == 1

        # 3. Broadcast announcement to ALL active employees
        bcast = client.post(
            "/api/notifications/send",
            headers=hr_hdr,
            json={"target_mode": "ALL", "title": "Town Hall", "message": "All-hands meeting Friday at 5 PM."},
        )
        assert bcast.status_code == 200
        assert bcast.json()["sent_count"] >= 2

        titles_a = [n["title"] for n in client.get("/api/notifications", headers=a_hdr).json()["items"]]
        titles_b = [n["title"] for n in client.get("/api/notifications", headers=b_hdr).json()["items"]]
        assert "Private HR Note" in titles_a
        assert "Private HR Note" not in titles_b
        assert "Town Hall" in titles_a and "Town Hall" in titles_b
    finally:
        db_session.query(Notification).filter(
            Notification.event_type.in_(["PROFILE_DOC_REMINDER", "CUSTOM_NOTIFICATION", "BROADCAST_ANNOUNCEMENT"])
        ).delete(synchronize_session=False)
        emp_a.user_id = orig_a
        emp_b.user_id = orig_b
        db_session.commit()
        if created_uids:
            db_session.query(User).filter(User.id.in_(created_uids)).delete(synchronize_session=False)
            db_session.commit()


def test_letter_draft_preview_before_issue_and_employee_profile_visibility(db_session):
    """Verify HR can preview DRAFT letter text & DOCX before approving, and ISSUED letter appears in employee profile + notification."""
    import io
    import os
    from docx import Document as DocxDoc
    from app.models import DocumentTemplate, GeneratedDocument, Notification

    emp = db_session.query(Employee).filter(Employee.employee_id == "EXP-101").first()
    orig_uid = emp.user_id
    u_emp = u_hr = None
    tpl_id = letter_id = None
    cleanup_paths = []

    try:
        u_emp = User(
            username="ltr_emp_101",
            email="ltr_emp_101@example.com",
            password_hash=get_password_hash("LtrEmpPass2026!"),
            role="EMPLOYEE",
            account_status="ACTIVE",
            token_version=1,
        )
        u_hr = User(
            username="ltr_hr_admin",
            email="ltr_hr_admin@example.com",
            password_hash=get_password_hash("LtrHrAdminPass2026!"),
            role="HR_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add_all([u_emp, u_hr])
        db_session.flush()
        emp.user_id = u_emp.id
        db_session.commit()

        emp_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_emp.username, 'role': 'EMPLOYEE', 'token_version': 1})}"}
        hr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_hr.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}

        # 1. Upload active OFFER_LETTER DOCX template
        d = DocxDoc()
        d.add_paragraph("Dear {{employee_name}}, welcome to {{department}} as {{designation}}.")
        buf = io.BytesIO()
        d.save(buf)
        up_tpl = client.post(
            "/api/hr/document-templates/upload",
            headers=hr_hdr,
            data={"name": "Preview Test Offer", "document_type": "OFFER_LETTER", "target_audience": "EMPLOYEE", "activate_immediately": "true"},
            files={"file": ("offer_preview.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_tpl.status_code == 201
        tpl_id = up_tpl.json()["id"]
        tpl_row = db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_id).first()
        cleanup_paths.append(tpl_row.storage_path)

        # 2. Create DRAFT letter
        draft = client.post(
            "/api/hr/letters/offer",
            headers=hr_hdr,
            json={"document_type": "OFFER_LETTER", "employee_id": "EXP-101", "authorized_signatory": "HR Director"},
        )
        assert draft.status_code == 201
        letter_id = draft.json()["id"]
        assert draft.json()["status"] == "DRAFT"

        # 3. Preview DRAFT (JSON text + DOCX download) BEFORE issuing
        prev = client.get(f"/api/hr/letters/{letter_id}/preview", headers=hr_hdr)
        assert prev.status_code == 200
        assert any(emp.name in line for line in prev.json()["rendered_lines"])

        prev_docx = client.get(f"/api/hr/letters/{letter_id}/preview-docx", headers=hr_hdr)
        assert prev_docx.status_code == 200
        assert prev_docx.content[:2] == b"PK"

        # Draft is NOT visible to employee yet
        assert all(l["id"] != letter_id for l in client.get("/api/me/letters", headers=emp_hdr).json())

        # 4. Approve & Send -> visible in employee /api/me/letters, HR Dedicated Dashboard, and employee notifications
        iss = client.post(f"/api/hr/letters/{letter_id}/approve-issue", headers=hr_hdr, json={})
        assert iss.status_code == 200
        ltr_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == letter_id).first()
        cleanup_paths.append(ltr_row.storage_path)

        me_ltrs = client.get("/api/me/letters", headers=emp_hdr).json()
        assert any(l["id"] == letter_id for l in me_ltrs)

        dash_ltrs = client.get("/api/employees/EXP-101/dashboard", headers=hr_hdr).json()["issued_letters"]
        assert any(l["id"] == letter_id for l in dash_ltrs)

        emp_notifs = client.get("/api/notifications", headers=emp_hdr).json()["items"]
        assert any(n["event_type"] == "LETTER_ISSUED" for n in emp_notifs)
    finally:
        db_session.query(Notification).filter(Notification.event_type == "LETTER_ISSUED").delete(synchronize_session=False)
        if letter_id:
            db_session.query(GeneratedDocument).filter(GeneratedDocument.id == letter_id).delete()
        if tpl_id:
            db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_id).delete()
        emp.user_id = orig_uid
        db_session.commit()
        if u_emp:
            db_session.query(User).filter(User.id == u_emp.id).delete()
        if u_hr:
            db_session.query(User).filter(User.id == u_hr.id).delete()
        db_session.commit()
        for p in cleanup_paths:
            if p and os.path.exists(p):
                os.remove(p)


def test_unified_13_letter_templates_prefill_signature_and_letterhead_docx(db_session):
    """Verify all 13 built-in letter types, profile auto-fill, signature PNG upload, and rendering onto a blank Word letterhead."""
    import base64
    import io
    import os
    from docx import Document as DocxDoc
    from app.models import DocumentTemplate, GeneratedDocument
    from app.services.letter_service import get_signature_by_id, _signatures_index_path

    u_hr = None
    tpl_id = letter_id = None
    cleanup_paths = []
    sig_id = None

    try:
        u_hr = User(
            username="u13_hr_admin",
            email="u13_hr_admin@example.com",
            password_hash=get_password_hash("Unified13HrPass2026!"),
            role="HR_ADMIN",
            account_status="ACTIVE",
            token_version=1,
        )
        db_session.add(u_hr)
        db_session.commit()
        hr_hdr = {"Authorization": f"Bearer {create_access_token({'sub': u_hr.username, 'role': 'HR_ADMIN', 'token_version': 1})}"}

        # 1. Catalog returns all 13 official letter types
        cat = client.get("/api/hr/letters/catalog", headers=hr_hdr)
        assert cat.status_code == 200
        assert len(cat.json()["letter_types"]) == 13

        # 2. Upload blank Universal Company Letterhead (.docx with header only)
        d = DocxDoc()
        d.sections[0].header.paragraphs[0].text = "EXPANDIT OFFICIAL COMPANY LETTERHEAD"
        buf = io.BytesIO()
        d.save(buf)
        up_tpl = client.post(
            "/api/hr/document-templates/upload",
            headers=hr_hdr,
            data={"name": "Universal Letterhead", "document_type": "COMPANY_LETTERHEAD", "target_audience": "BOTH", "activate_immediately": "true"},
            files={"file": ("letterhead.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert up_tpl.status_code == 201
        tpl_id = up_tpl.json()["id"]
        cleanup_paths.append(db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_id).first().storage_path)

        # 3. Upload valid 1x1 PNG authority signature
        png_1x1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        up_sig = client.post(
            "/api/hr/letters/signatures",
            headers=hr_hdr,
            data={"signatory_name": "Ankit Raj", "signatory_designation": "Director"},
            files={"file": ("sig.png", png_1x1, "image/png")},
        )
        assert up_sig.status_code == 201
        sig_id = up_sig.json()["id"]
        sig_meta = get_signature_by_id(sig_id)
        if sig_meta:
            cleanup_paths.append(sig_meta["storage_path"])

        # 4. Prefill PROMOTION_LETTER for EXP-101
        pf = client.get("/api/hr/letters/prefill?document_type=PROMOTION_LETTER&employee_id=EXP-101", headers=hr_hdr)
        assert pf.status_code == 200
        fields = {f["key"]: f for f in pf.json()["fields"]}
        assert fields["employee_name"]["auto_filled"] is True
        assert fields["new_designation"]["auto_filled"] is False

        # 5. Generate draft on universal letterhead with signature & missing fields filled
        gen = client.post(
            "/api/hr/letters/generate-draft",
            headers=hr_hdr,
            json={
                "document_type": "PROMOTION_LETTER",
                "employee_id": "EXP-101",
                "signature_id": sig_id,
                "fields": {
                    "employee_name": fields["employee_name"]["value"],
                    "employee_id": "EXP-101",
                    "department": fields["department"]["value"],
                    "previous_designation": fields["previous_designation"]["value"],
                    "new_designation": "Lead Engineer",
                    "previous_department": fields["department"]["value"],
                    "new_department": fields["department"]["value"],
                    "effective_date": "2026-12-20",
                    "new_reporting_manager": "CTO",
                },
            },
        )
        assert gen.status_code == 201
        letter_id = gen.json()["id"]

        # 6. Preview contains injected built-in body + signature indicator, and Approve & Issue produces valid DOCX
        prev = client.get(f"/api/hr/letters/{letter_id}/preview", headers=hr_hdr)
        assert prev.status_code == 200
        joined = "\n".join(prev.json()["rendered_lines"])
        assert "PROMOTION LETTER" in joined
        assert "Lead Engineer" in joined
        assert "Signature Image Attached" in joined

        iss = client.post(f"/api/hr/letters/{letter_id}/approve-issue", headers=hr_hdr, json={})
        assert iss.status_code == 200
        ltr_row = db_session.query(GeneratedDocument).filter(GeneratedDocument.id == letter_id).first()
        cleanup_paths.append(ltr_row.storage_path)
        assert os.path.isfile(ltr_row.storage_path)
    finally:
        if letter_id:
            db_session.query(GeneratedDocument).filter(GeneratedDocument.id == letter_id).delete()
        if tpl_id:
            db_session.query(DocumentTemplate).filter(DocumentTemplate.id == tpl_id).delete()
        if u_hr:
            db_session.query(User).filter(User.id == u_hr.id).delete()
        db_session.commit()
        for p in cleanup_paths:
            if p and os.path.exists(p):
                os.remove(p)
