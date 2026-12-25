# Expandit HRMS — Architecture, Security & Operations Guide

> **Scope Note:** Upgraded from the Expandit Attendance Management System across Phases 0–15 strictly on localhost. **Payroll, payslips, and bank salary transfers are explicitly excluded by project scope.**

---

## 1. Technology Stack
- **Frontend:** React 19, TypeScript, Vite 8 (vendor chunk splitting, `sourcemap: false`), Tailwind CSS 4, Lucide Icons, Recharts.
- **Backend:** Python 3.14, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.x, Alembic, Argon2id (`argon2-cffi`), `python-docx`.
- **Database:** PostgreSQL (Neon-compatible pooled connection config in `backend/app/database.py`).
- **Real-Time & Background:** Authenticated role-scoped Server-Sent Events (`/api/events/stream`), 20:00 IST auto-checkout sweep, and periodic housekeeping sweep.

---

## 2. Modules Implemented (Phases 0–15)
1. **Authentication & Sessions (`backend/app/routers/auth.py`, `rate_limiter.py`):**
   - Argon2id password hashing (19 MiB, t=2, p=1) with transparent bcrypt rehash on login and NIST SP 800-63B-4 length policy (15–128 chars).
   - Exact **5 failed attempts → 180-second lockout** persisted in `auth_throttle_state` (and Redis if `REDIS_URL` is configured).
   - 15-minute JWT access tokens (in-memory on frontend, never in `localStorage` or URLs) + rotating `HttpOnly` refresh cookie (`path="/api/auth"`) with replay detection.
   - Pre-email first-time login via one-time activation token forcing Create/Confirm Password (`InitialPasswordSetup.tsx`, Super Admin excluded).
2. **5-Role RBAC & User Management (`backend/app/rbac.py`, `routers/users.py`):**
   - Canonical roles: `SUPER_ADMIN`, `HR_ADMIN`, `MANAGER`, `EMPLOYEE`, `AUDITOR` (strictly read-only).
   - Default-deny `require_permission(...)` enforcement on backend routes + Super Admin password reset & session revocation.
3. **Employee Master, Self-Service & Private Documents (`routers/me.py`, `routers/documents.py`):**
   - Personal dashboard (`/api/me/*`), profile details, emergency contacts, education, employment history, manager-scoped `/api/me/team`.
   - Private employee documents with magic-byte + active-PDF scanning, SHA-256 checksums, UUID storage, and strict owner/HR download isolation.
4. **Recruitment, Onboarding & Intern Management (`routers/recruitment.py`):**
   - Job openings (`FULL_TIME`, `PART_TIME`, `CONTRACT`, `INTERN`), candidates, applications, interviews, conversion to Employee, and onboarding checklists.
5. **Official Company Letterhead Templates & Letters (`routers/letters.py`, `services/letter_service.py`):**
   - Versioned DOCX letterhead templates (`OFFER_LETTER`, `INTERN_OFFER_LETTER`, `APPOINTMENT_LETTER`, `EXPERIENCE_LETTER`, `RELIEVING_LETTER`, `LOR`).
   - Exit-verification gate for Experience/Relieving letters; referee-approval gate for LORs; immutable issued letter downloads.
6. **Enhanced Leave Management (`services/leave_service.py`, `routers/leaves.py`, `routers/me.py`):**
   - Preserves `CL` and `MEDICAL` only (`PL` rejected; medical attachment mandatory).
   - Idempotent leave-balance ledger (`leave_policies`, `employee_leave_balances`, `leave_balance_transactions`), cancellation with automatic balance refund and `ON_LEAVE` cleanup, and HR balance adjustments.
7. **Employee Asset Management & Exit Management (`routers/assets_exit.py`):**
   - Asset registry, assignment/return custody history, self-service `/api/me/assets`.
   - Exit clearance workflow blocking completion while any company asset is unreturned; completing exit deactivates employee/user, bumps `token_version`, and revokes all active sessions immediately.
8. **In-App Notifications & Hardened Security Controls (`routers/notifications.py`, `main.py`, `events.py`):**
   - Role/owner-scoped notifications with Navbar bell dropdown.
   - Authenticated, role-isolated SSE stream, CSRF `Origin` checks on cookie auth routes, hardened CSP/HSTS/`Cache-Control: no-store`, payload size limits (`413`), and production OpenAPI disablement.

---

## 3. Alembic Migration Chain (`0001` → `0010`)
All migrations are additive and non-destructive:
1. `0001_baseline_token_version`
2. `0002_auth_security_tables`
3. `0003_rbac_and_account_linking`
4. `0004_employee_sidecar_tables`
5. `0005_employee_documents`
6. `0006_recruitment_onboarding`
7. `0007_letter_templates_docs`
8. `0008_leave_policies_balances`
9. `0009_assets_and_exit_mgmt`
10. `0010_perf_composite_indexes` *(Current Head)*

---

## 4. Local Development, Backup & Verification Commands
- **Start Backend (localhost:8000):** `d:\Attendance_system\backend\.venv\Scripts\python.exe d:\Attendance_system\backend\run.py`
- **Start Frontend (localhost:5173):** `npm --prefix d:\Attendance_system\frontend run dev`
- **Local DB Backup:** `powershell -NoProfile -ExecutionPolicy Bypass -File .\backup_database.ps1`
- **DB Integrity Preflight:** `d:\Attendance_system\backend\.venv\Scripts\python.exe backend\scripts\db_preflight_check.py`
- **Full Backend Test Suite (75 tests):** `d:\Attendance_system\backend\.venv\Scripts\pytest.exe backend\tests -v`
- **Frontend Production Build:** `npm --prefix d:\Attendance_system\frontend run build`
- **Isolated Scalability Benchmark:** `d:\Attendance_system\backend\.venv\Scripts\python.exe backend\scripts\benchmark_scalability.py`

---

## 5. Production Rollout Checklist (For Future Owner-Approved Deployment)
Do **not** execute until you explicitly approve GitHub sync and production rollout:
1. Take and verify a full Neon PostgreSQL backup + schema dump.
2. Verify `ENVIRONMENT=production`, `DATABASE_URL` (pooled Neon URL), strong `JWT_SECRET_KEY`, `ALLOWED_ORIGINS`, and `TRUSTED_PROXY_IPS` in hosting env vars.
3. Review and run `alembic upgrade head` against a staging clone first, then production.
4. Run `db_preflight_check.py` and verify `/api/health` returns `200`, `/docs` returns `404`, and `/api/events/stream` returns `401` unauthenticated.
5. Rollback plan: revert application deployment to the previous commit and restore from the pre-migration backup if needed (forward-only migrations preserve all pre-existing tables and rows).
