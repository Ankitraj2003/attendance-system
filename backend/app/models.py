from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Boolean, Date, DateTime, Float, 
    Text, ForeignKey, UniqueConstraint, Index
)
from sqlalchemy.orm import relationship
from app.database import Base

def utcnow():
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, index=True, nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    token_version = Column(Integer, default=1, nullable=False)
    role = Column(String(50), default="EMPLOYEE", nullable=False) # SUPER_ADMIN, HR_ADMIN, MANAGER, EMPLOYEE, AUDITOR (legacy: ADMIN)
    account_status = Column(String(50), default="ACTIVE", nullable=False) # ACTIVE, INACTIVE
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    must_change_password = Column(Boolean, default=False, nullable=False)
    password_changed_at = Column(DateTime(timezone=True), nullable=True)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    mfa_enabled = Column(Boolean, default=False, nullable=False)
    mfa_secret_enc = Column(String(255), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    employee = relationship("Employee", back_populates="user", uselist=False)
    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")

class WorkSchedule(Base):
    __tablename__ = "work_schedules"

    id = Column(Integer, primary_key=True, index=True)
    schedule_name = Column(String(100), unique=True, nullable=False)
    start_time = Column(String(10), default="10:00", nullable=False) # HH:MM (10:00 AM)
    end_time = Column(String(10), default="19:00", nullable=False)   # HH:MM (07:00 PM)
    working_days = Column(String(255), default="Monday,Tuesday,Wednesday,Thursday,Friday,Saturday", nullable=False)
    late_arrival_threshold_minutes = Column(Integer, default=15, nullable=False)
    minimum_hours_full_day = Column(Float, default=8.0, nullable=False)
    minimum_hours_half_day = Column(Float, default=4.0, nullable=False)
    is_overnight = Column(Boolean, default=False, nullable=False)
    effective_date = Column(Date, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    employees = relationship("Employee", back_populates="schedule")

class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), nullable=False) # e.g. EXP001
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    employee_number = Column(String(50), unique=True, nullable=False)
    name = Column(String(150), nullable=False, index=True)
    work_email = Column(String(255), unique=True, index=True, nullable=False)
    department = Column(String(100), nullable=False, index=True)
    designation = Column(String(100), nullable=False)
    date_of_joining = Column(Date, nullable=False)
    date_of_exit = Column(Date, nullable=True) # Automatically stamped when deactivated
    employment_status = Column(String(50), default="FULL_TIME", nullable=False) # FULL_TIME, PART_TIME, CONTRACT
    account_status = Column(String(50), default="ACTIVE", nullable=False) # ACTIVE, INACTIVE

    token_secret = Column(String(100), unique=True, index=True, nullable=False) # Reusable secure personal link
    assigned_schedule_id = Column(Integer, ForeignKey("work_schedules.id", ondelete="SET NULL"), nullable=True)
    manager_employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="SET NULL"), nullable=True, index=True)
    weekly_off_days = Column(String(100), default="Sunday", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("employee_id", name="uq_employees_employee_id"),
    )

    user = relationship("User", back_populates="employee")
    schedule = relationship("WorkSchedule", back_populates="employees")
    attendance_records = relationship("AttendanceRecord", back_populates="employee", cascade="all, delete-orphan")
    leave_requests = relationship("LeaveRequest", back_populates="employee", cascade="all, delete-orphan")
    attachments = relationship("AttendanceAttachment", back_populates="employee", cascade="all, delete-orphan")

class AttendanceRecord(Base):
    __tablename__ = "attendance_records"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False, index=True)
    attendance_date = Column(Date, nullable=False, index=True)
    attendance_classification = Column(String(50), nullable=False, default="PRESENT") # PRESENT, ABSENT, HALF_DAY, ON_LEAVE
    day_type = Column(String(50), nullable=False, default="FULL_DAY") # FULL_DAY, HALF_DAY
    check_in_timestamp = Column(DateTime(timezone=True), nullable=True)
    check_out_timestamp = Column(DateTime(timezone=True), nullable=True)
    recorded_working_duration = Column(Float, nullable=True) # in decimal hours
    is_late = Column(Boolean, default=False, nullable=False)
    is_early_departure = Column(Boolean, default=False, nullable=False)
    is_incomplete = Column(Boolean, default=False, nullable=False) # check-in without check-out or vice versa
    is_manually_corrected = Column(Boolean, default=False, nullable=False)
    correction_reason = Column(String(255), nullable=True)
    corrected_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    schedule_id = Column(Integer, ForeignKey("work_schedules.id", ondelete="SET NULL"), nullable=True)
    related_leave_id = Column(Integer, ForeignKey("leave_requests.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("employee_id", "attendance_date", name="uq_employee_attendance_date"),
        Index("idx_att_emp_date", "employee_id", "attendance_date"),
        Index("idx_att_date_status", "attendance_date", "attendance_classification"),
    )

    employee = relationship("Employee", back_populates="attendance_records")
    schedule = relationship("WorkSchedule")
    related_leave = relationship("LeaveRequest", back_populates="attendance_records")

class LeaveRequest(Base):
    __tablename__ = "leave_requests"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False, index=True)
    leave_type = Column(String(50), nullable=False) # PL, CL, MEDICAL
    start_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=False, index=True)
    reason = Column(Text, nullable=False)
    status = Column(String(50), default="PENDING", nullable=False, index=True) # PENDING, APPROVED, REJECTED
    reviewer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_timestamp = Column(DateTime(timezone=True), nullable=True)
    decision_remarks = Column(Text, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    employee = relationship("Employee", back_populates="leave_requests")
    reviewer = relationship("User")
    attachments = relationship("AttendanceAttachment", back_populates="leave_request", cascade="all, delete-orphan")
    attendance_records = relationship("AttendanceRecord", back_populates="related_leave")

class AttendanceAttachment(Base):
    __tablename__ = "attendance_attachments"

    id = Column(Integer, primary_key=True, index=True)
    leave_request_id = Column(Integer, ForeignKey("leave_requests.id", ondelete="CASCADE"), nullable=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), unique=True, nullable=False)
    mime_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    storage_path = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    employee = relationship("Employee", back_populates="attachments")
    leave_request = relationship("LeaveRequest", back_populates="attachments")

class Holiday(Base):
    __tablename__ = "holidays"

    id = Column(Integer, primary_key=True, index=True)
    holiday_date = Column(Date, unique=True, nullable=False, index=True)
    description = Column(String(200), nullable=False)
    scope_department = Column(String(100), default="ALL", nullable=False)
    holiday_type = Column(String(50), default="PUBLIC", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    recipient_role = Column(String(50), default="ADMIN", nullable=False) # ADMIN, EMPLOYEE
    recipient_id = Column(String(50), nullable=True)
    event_type = Column(String(50), nullable=False) # CHECK_IN, CHECK_OUT, LEAVE_REQUEST, LEAVE_DECISION, EXCEPTION
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    related_entity_type = Column(String(50), nullable=True)
    related_entity_id = Column(String(50), nullable=True)
    is_read = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor = Column(String(100), nullable=False)
    actor_role = Column(String(50), nullable=False)
    action = Column(String(100), nullable=False) # CORRECTION, APPROVAL, REJECTION, EMPLOYEE_UPDATE, etc.
    entity_type = Column(String(50), nullable=False) # ATTENDANCE, LEAVE, EMPLOYEE
    entity_id = Column(String(100), nullable=False)
    before_values = Column(Text, nullable=True) # JSON
    after_values = Column(Text, nullable=True)  # JSON
    reason = Column(Text, nullable=True)
    ip_address = Column(String(100), nullable=True)
    timestamp = Column(DateTime(timezone=True), default=utcnow, nullable=False)

class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuthThrottleState(Base):
    __tablename__ = "auth_throttle_state"

    subject_key_hash = Column(String(128), primary_key=True)
    failed_count = Column(Integer, default=0, nullable=False)
    window_started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), unique=True, index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    refresh_token_hash = Column(String(128), unique=True, index=True, nullable=False)
    ip_address = Column(String(100), nullable=True)
    user_agent = Column(String(255), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    last_activity_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="sessions")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    token_hash = Column(String(128), unique=True, index=True, nullable=False)
    initiated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, index=True, nullable=False)
    description = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Permission(Base):
    __tablename__ = "permissions"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(100), unique=True, index=True, nullable=False)
    description = Column(String(255), nullable=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"

    id = Column(Integer, primary_key=True, index=True)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True)
    permission_id = Column(Integer, ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
    )


class UserRoleAssignment(Base):
    __tablename__ = "user_role_assignments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="uq_user_role_assignment"),
    )


class EmployeeProfileDetail(Base):
    __tablename__ = "employee_profile_details"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), unique=True, index=True, nullable=False)
    phone_number = Column(String(30), nullable=True)
    personal_email = Column(String(255), nullable=True)
    date_of_birth = Column(Date, nullable=True)
    gender = Column(String(30), nullable=True)
    current_address = Column(Text, nullable=True)
    permanent_address = Column(Text, nullable=True)
    blood_group = Column(String(15), nullable=True)
    bio = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class EmployeeEmergencyContact(Base):
    __tablename__ = "employee_emergency_contacts"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    contact_name = Column(String(150), nullable=False)
    relationship_type = Column(String(60), nullable=False)
    phone_number = Column(String(30), nullable=False)
    alternate_phone = Column(String(30), nullable=True)
    is_primary = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmployeeEducationRecord(Base):
    __tablename__ = "employee_education_records"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    qualification = Column(String(150), nullable=False)
    institution = Column(String(200), nullable=False)
    field_of_study = Column(String(150), nullable=True)
    graduation_year = Column(Integer, nullable=True)
    verification_status = Column(String(30), default="PENDING", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmployeePreviousEmployment(Base):
    __tablename__ = "employee_previous_employment"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    employer_name = Column(String(200), nullable=False)
    designation = Column(String(150), nullable=False)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    verification_status = Column(String(30), default="PENDING", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmploymentHistory(Base):
    __tablename__ = "employment_history"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    change_type = Column(String(50), nullable=False)  # JOINED, PROMOTION, TRANSFER, STATUS_CHANGE, EXIT
    department = Column(String(100), nullable=False)
    designation = Column(String(100), nullable=False)
    manager_employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="SET NULL"), nullable=True)
    employment_status = Column(String(50), nullable=False)
    effective_date = Column(Date, nullable=False)
    remarks = Column(Text, nullable=True)
    recorded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmployeeDocument(Base):
    __tablename__ = "employee_documents"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    category = Column(String(50), nullable=False)  # ID_PROOF, EDUCATION, EXPERIENCE, MEDICAL, OTHER
    title = Column(String(200), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), unique=True, nullable=False)
    storage_path = Column(String(500), nullable=False)
    mime_type = Column(String(100), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_checksum = Column(String(64), nullable=False)
    verification_status = Column(String(30), default="PENDING", nullable=False)  # PENDING, VERIFIED, REJECTED
    verified_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    expiry_date = Column(Date, nullable=True)
    uploaded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class JobOpening(Base):
    __tablename__ = "job_openings"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(150), nullable=False)
    department = Column(String(100), nullable=False, index=True)
    employment_type = Column(String(50), default="FULL_TIME", nullable=False)  # FULL_TIME, PART_TIME, CONTRACT, INTERN
    vacancies = Column(Integer, default=1, nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(30), default="OPEN", nullable=False, index=True)  # OPEN, ON_HOLD, CLOSED
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Candidate(Base):
    __tablename__ = "candidates"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(150), nullable=False)
    email = Column(String(255), index=True, nullable=False)
    phone = Column(String(30), nullable=True)
    candidate_type = Column(String(30), default="EMPLOYEE", nullable=False)  # EMPLOYEE, INTERN
    source = Column(String(100), nullable=True)
    resume_filename = Column(String(255), nullable=True)
    resume_storage_path = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False)
    job_opening_id = Column(Integer, ForeignKey("job_openings.id", ondelete="CASCADE"), index=True, nullable=False)
    stage = Column(String(30), default="APPLIED", nullable=False, index=True)  # APPLIED, SCREENING, INTERVIEW, SELECTED, OFFERED, HIRED, REJECTED
    notes = Column(Text, nullable=True)
    converted_employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    candidate = relationship("Candidate")
    job_opening = relationship("JobOpening")


class Interview(Base):
    __tablename__ = "interviews"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), index=True, nullable=False)
    interviewer_name = Column(String(150), nullable=False)
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    mode = Column(String(30), default="ONLINE", nullable=False)  # ONLINE, IN_PERSON, PHONE
    feedback = Column(Text, nullable=True)
    rating = Column(Integer, nullable=True)
    decision = Column(String(30), default="PENDING", nullable=False)  # PENDING, PASS, FAIL
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class OnboardingTask(Base):
    __tablename__ = "onboarding_tasks"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=True)
    application_id = Column(Integer, ForeignKey("applications.id", ondelete="CASCADE"), index=True, nullable=True)
    task_title = Column(String(200), nullable=False)
    category = Column(String(50), default="ORIENTATION", nullable=False)  # DOCUMENTS, IT_SETUP, POLICY, ORIENTATION
    status = Column(String(30), default="PENDING", nullable=False)  # PENDING, COMPLETED
    due_date = Column(Date, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class DocumentCategory(Base):
    __tablename__ = "document_categories"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(60), unique=True, index=True, nullable=False)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    is_system = Column(Boolean, default=False, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DocumentCompanySettings(Base):
    __tablename__ = "document_company_settings"

    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String(200), default="Expandit", nullable=False)
    company_address = Column(Text, default="", nullable=False)
    company_email = Column(String(255), default="", nullable=False)
    company_phone = Column(String(50), default="", nullable=False)
    company_website = Column(String(255), default="", nullable=False)
    default_signatory_name = Column(String(150), default="HR Director", nullable=False)
    default_signatory_designation = Column(String(150), default="Authorized Signatory", nullable=False)
    document_number_prefix = Column(String(20), default="EXP", nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DocumentTemplate(Base):
    __tablename__ = "document_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    document_type = Column(String(50), index=True, nullable=False)  # OFFER_LETTER, INTERNSHIP_OFFER_LETTER, EXPERIENCE_LETTER, RELIEVING_LETTER, LOR, APPOINTMENT_LETTER
    category_id = Column(Integer, ForeignKey("document_categories.id", ondelete="SET NULL"), index=True, nullable=True)
    description = Column(Text, nullable=True)
    template_group_key = Column(String(100), index=True, nullable=True)
    target_audience = Column(String(30), default="BOTH", nullable=False)  # EMPLOYEE, INTERN, BOTH
    version = Column(Integer, default=1, nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), unique=True, nullable=False)
    storage_path = Column(String(500), nullable=False)
    sha256_checksum = Column(String(64), nullable=False)
    detected_placeholders = Column(Text, nullable=True)  # JSON list
    is_active = Column(Boolean, default=False, nullable=False, index=True)
    uploaded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DocumentTemplateField(Base):
    __tablename__ = "document_template_fields"

    id = Column(Integer, primary_key=True, index=True)
    template_id = Column(Integer, ForeignKey("document_templates.id", ondelete="CASCADE"), index=True, nullable=False)
    template_version = Column(Integer, default=1, nullable=False)
    placeholder_name = Column(String(100), nullable=False)
    field_label = Column(String(150), nullable=False)
    field_type = Column(String(40), default="TEXT", nullable=False)  # TEXT, NUMBER, DATE, EMAIL, PHONE, TEXTAREA, DROPDOWN, EMPLOYEE_DB, COMPANY_SETTING
    data_source = Column(String(30), default="MANUAL", nullable=False)  # EMPLOYEE_DB, COMPANY_SETTINGS, MANUAL
    database_field_mapping = Column(String(100), nullable=True)
    required = Column(Boolean, default=True, nullable=False)
    editable = Column(Boolean, default=True, nullable=False)
    default_value = Column(Text, nullable=True)
    dropdown_options = Column(Text, nullable=True)  # JSON array of strings
    display_order = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("template_id", "placeholder_name", name="uq_doc_tpl_field_placeholder"),
    )


class GeneratedDocument(Base):
    __tablename__ = "generated_documents"

    id = Column(Integer, primary_key=True, index=True)
    document_number = Column(String(80), unique=True, index=True, nullable=False)
    document_type = Column(String(50), index=True, nullable=False)
    template_id = Column(Integer, ForeignKey("document_templates.id", ondelete="SET NULL"), nullable=True)
    template_version = Column(Integer, default=1, nullable=False)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=True)
    recipient_name = Column(String(150), nullable=False)
    recipient_email = Column(String(255), nullable=True)
    status = Column(String(30), default="DRAFT", nullable=False, index=True)  # DRAFT, APPROVED, ISSUED, REVOKED
    placeholder_values = Column(Text, nullable=True)  # JSON snapshot
    stored_filename = Column(String(255), unique=True, nullable=True)
    storage_path = Column(String(500), nullable=True)
    docx_storage_path = Column(String(500), nullable=True)
    pdf_storage_path = Column(String(500), nullable=True)
    pdf_sha256_checksum = Column(String(64), nullable=True)
    job_status = Column(String(30), default="COMPLETED", nullable=True, index=True)  # QUEUED, PROCESSING, COMPLETED, FAILED
    job_error = Column(Text, nullable=True)
    idempotency_key = Column(String(120), nullable=True, index=True)
    mime_type = Column(String(100), nullable=True)
    sha256_checksum = Column(String(64), nullable=True)
    authorized_signatory = Column(String(150), nullable=True)
    referee_name = Column(String(150), nullable=True)
    remarks = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    issued_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class DocumentAuditLog(Base):
    __tablename__ = "document_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("generated_documents.id", ondelete="CASCADE"), index=True, nullable=True)
    template_id = Column(Integer, ForeignKey("document_templates.id", ondelete="SET NULL"), index=True, nullable=True)
    action = Column(String(60), nullable=False)
    performed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    performed_by_username = Column(String(100), nullable=False)
    timestamp = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    additional_details = Column(Text, nullable=True)


class LeavePolicy(Base):
    __tablename__ = "leave_policies"

    id = Column(Integer, primary_key=True, index=True)
    leave_type = Column(String(50), unique=True, index=True, nullable=False)  # CL, MEDICAL
    name = Column(String(120), nullable=False)
    annual_quota = Column(Float, default=12.0, nullable=False)
    carry_forward_limit = Column(Float, default=0.0, nullable=False)
    requires_document = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class EmployeeLeaveBalance(Base):
    __tablename__ = "employee_leave_balances"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    leave_type = Column(String(50), nullable=False)
    year = Column(Integer, nullable=False)
    opening_balance = Column(Float, default=0.0, nullable=False)
    accrued_days = Column(Float, default=0.0, nullable=False)
    used_days = Column(Float, default=0.0, nullable=False)
    adjusted_days = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("employee_id", "leave_type", "year", name="uq_emp_leave_balance_year"),
    )


class LeaveBalanceTransaction(Base):
    __tablename__ = "leave_balance_transactions"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    leave_type = Column(String(50), nullable=False)
    year = Column(Integer, nullable=False)
    transaction_type = Column(String(30), nullable=False)  # OPENING, ACCRUAL, APPROVED_LEAVE, CANCELLATION_REFUND, ADJUSTMENT
    days_delta = Column(Float, nullable=False)
    related_leave_request_id = Column(Integer, ForeignKey("leave_requests.id", ondelete="SET NULL"), index=True, nullable=True)
    remarks = Column(Text, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CompanyAsset(Base):
    __tablename__ = "company_assets"

    id = Column(Integer, primary_key=True, index=True)
    asset_tag = Column(String(64), unique=True, index=True, nullable=False)
    category = Column(String(50), nullable=False)  # LAPTOP, MONITOR, PHONE, ID_CARD, ACCESS_CARD, PERIPHERAL, OTHER
    brand_model = Column(String(150), nullable=False)
    serial_number = Column(String(120), nullable=True)
    status = Column(String(30), default="AVAILABLE", nullable=False)  # AVAILABLE, ASSIGNED, MAINTENANCE, RETIRED
    assigned_employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="SET NULL"), index=True, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class AssetAssignment(Base):
    __tablename__ = "asset_assignments"

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("company_assets.id", ondelete="CASCADE"), index=True, nullable=False)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    assigned_date = Column(Date, nullable=False)
    returned_date = Column(Date, nullable=True)
    condition_on_issue = Column(String(100), default="GOOD", nullable=False)
    condition_on_return = Column(String(100), nullable=True)
    status = Column(String(30), default="ASSIGNED", nullable=False)  # ASSIGNED, RETURNED
    assigned_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    returned_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ExitCase(Base):
    __tablename__ = "exit_cases"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), ForeignKey("employees.employee_id", ondelete="CASCADE"), index=True, nullable=False)
    resignation_date = Column(Date, nullable=False)
    last_working_date = Column(Date, nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(30), default="CLEARANCE_PENDING", nullable=False)  # CLEARANCE_PENDING, COMPLETED, CANCELLED
    assets_cleared = Column(Boolean, default=False, nullable=False)
    it_access_revoked = Column(Boolean, default=False, nullable=False)
    knowledge_transfer_done = Column(Boolean, default=False, nullable=False)
    hr_exit_interview_done = Column(Boolean, default=False, nullable=False)
    remarks = Column(Text, nullable=True)
    initiated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
