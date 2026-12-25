"""Recruitment, Intern Pipeline, and Onboarding Checklist APIs (Payroll Excluded)."""
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Application,
    AuditLog,
    Candidate,
    Employee,
    EmploymentHistory,
    Interview,
    JobOpening,
    OnboardingTask,
    User,
    WorkSchedule,
)
from app.rbac import require_permission
from app.routers.auth import get_client_ip

router = APIRouter(prefix="/api/hr", tags=["Recruitment & Onboarding"])

VALID_STAGES = {"APPLIED", "SCREENING", "INTERVIEW", "SELECTED", "OFFERED", "HIRED", "REJECTED"}
VALID_EMP_TYPES = {"FULL_TIME", "PART_TIME", "CONTRACT", "INTERN"}

DEFAULT_ONBOARDING_TASKS = [
    ("Verify Government ID & Address Proof", "DOCUMENTS"),
    ("Verify Education & Prior Employment Certificates", "DOCUMENTS"),
    ("Acknowledge Company Policies & Handbook", "POLICY"),
    ("Provision Verified Work Email & HRMS Login", "IT_SETUP"),
    ("Assign Work Schedule & Team Orientation", "ORIENTATION"),
]


class JobOpeningCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    department: str
    employment_type: str = "FULL_TIME"
    vacancies: int = 1
    description: Optional[str] = None


class JobOpeningUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Optional[str] = None
    department: Optional[str] = None
    employment_type: Optional[str] = None
    vacancies: Optional[int] = None
    description: Optional[str] = None
    status: Optional[str] = None


class CandidateCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    full_name: str
    email: EmailStr
    phone: Optional[str] = None
    candidate_type: str = "EMPLOYEE"  # EMPLOYEE or INTERN
    source: Optional[str] = None


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    candidate_id: int
    job_opening_id: int
    notes: Optional[str] = None


class ApplicationStageUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    stage: str
    notes: Optional[str] = None


class InterviewCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    interviewer_name: str
    scheduled_at: datetime
    mode: str = "ONLINE"
    feedback: Optional[str] = None
    rating: Optional[int] = None
    decision: str = "PENDING"


class ConvertToEmployeeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    employee_id: str
    employee_number: str
    work_email: EmailStr
    designation: str
    department: Optional[str] = None
    date_of_joining: date
    employment_status: Optional[str] = None  # defaults to job opening employment_type (e.g., FULL_TIME or INTERN)


class OnboardingTaskCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    employee_id: Optional[str] = None
    application_id: Optional[int] = None
    task_title: str
    category: str = "ORIENTATION"
    due_date: Optional[date] = None


class OnboardingTaskUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str  # PENDING or COMPLETED


# --- Job Openings ---
@router.get("/jobs")
def list_job_openings(
    status_filter: Optional[str] = Query(None),
    current_user: User = Depends(require_permission("employee.read.all")),
    db: Session = Depends(get_db),
):
    q = db.query(JobOpening)
    if status_filter and status_filter != "ALL":
        q = q.filter(JobOpening.status == status_filter.upper())
    jobs = q.order_by(JobOpening.created_at.desc()).all()
    return [
        {
            "id": j.id,
            "title": j.title,
            "department": j.department,
            "employment_type": j.employment_type,
            "vacancies": j.vacancies,
            "description": j.description,
            "status": j.status,
            "created_at": j.created_at.isoformat(),
        }
        for j in jobs
    ]


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def create_job_opening(
    payload: JobOpeningCreate,
    request: Request,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    emp_type = payload.employment_type.strip().upper()
    if emp_type not in VALID_EMP_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid employment_type. Allowed: {', '.join(sorted(VALID_EMP_TYPES))}")
    if payload.vacancies < 1:
        raise HTTPException(status_code=400, detail="Vacancies must be at least 1.")

    job = JobOpening(
        title=payload.title.strip(),
        department=payload.department.strip(),
        employment_type=emp_type,
        vacancies=payload.vacancies,
        description=payload.description,
        status="OPEN",
        created_by_user_id=hr_user.id,
    )
    db.add(job)
    db.flush()
    db.add(
        AuditLog(
            actor=hr_user.username,
            actor_role=hr_user.role,
            action="JOB_OPENING_CREATED",
            entity_type="RECRUITMENT",
            entity_id=str(job.id),
            reason=f"Opened {emp_type} role: {job.title}",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()
    db.refresh(job)
    return {"id": job.id, "title": job.title, "department": job.department, "employment_type": job.employment_type, "status": job.status}


@router.patch("/jobs/{job_id}")
def update_job_opening(
    job_id: int,
    payload: JobOpeningUpdate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    job = db.query(JobOpening).filter(JobOpening.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job opening not found")
    updates = payload.model_dump(exclude_unset=True)
    if "status" in updates:
        st = updates["status"].strip().upper()
        if st not in {"OPEN", "ON_HOLD", "CLOSED"}:
            raise HTTPException(status_code=400, detail="Invalid job status")
        updates["status"] = st
    if "employment_type" in updates:
        et = updates["employment_type"].strip().upper()
        if et not in VALID_EMP_TYPES:
            raise HTTPException(status_code=400, detail="Invalid employment_type")
        updates["employment_type"] = et
    for k, v in updates.items():
        setattr(job, k, v)
    db.commit()
    db.refresh(job)
    return {"id": job.id, "title": job.title, "status": job.status, "employment_type": job.employment_type}


# --- Candidates ---
@router.get("/candidates")
def list_candidates(
    current_user: User = Depends(require_permission("employee.read.all")),
    db: Session = Depends(get_db),
):
    cands = db.query(Candidate).order_by(Candidate.created_at.desc()).all()
    return [
        {
            "id": c.id,
            "full_name": c.full_name,
            "email": c.email,
            "phone": c.phone,
            "candidate_type": c.candidate_type,
            "source": c.source,
            "created_at": c.created_at.isoformat(),
        }
        for c in cands
    ]


@router.post("/candidates", status_code=status.HTTP_201_CREATED)
def create_candidate(
    payload: CandidateCreate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    ctype = payload.candidate_type.strip().upper()
    if ctype not in {"EMPLOYEE", "INTERN"}:
        raise HTTPException(status_code=400, detail="candidate_type must be EMPLOYEE or INTERN")
    cand = Candidate(
        full_name=payload.full_name.strip(),
        email=str(payload.email).strip().lower(),
        phone=payload.phone.strip() if payload.phone else None,
        candidate_type=ctype,
        source=payload.source.strip() if payload.source else None,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)
    return {"id": cand.id, "full_name": cand.full_name, "email": cand.email, "candidate_type": cand.candidate_type}


# --- Applications & Interviews ---
@router.get("/applications")
def list_applications(
    stage: Optional[str] = Query(None),
    current_user: User = Depends(require_permission("employee.read.all")),
    db: Session = Depends(get_db),
):
    q = db.query(Application)
    if stage and stage != "ALL":
        q = q.filter(Application.stage == stage.upper())
    apps = q.order_by(Application.created_at.desc()).all()
    return [
        {
            "id": a.id,
            "candidate_id": a.candidate_id,
            "candidate_name": a.candidate.full_name if a.candidate else None,
            "candidate_email": a.candidate.email if a.candidate else None,
            "candidate_type": a.candidate.candidate_type if a.candidate else "EMPLOYEE",
            "job_opening_id": a.job_opening_id,
            "job_title": a.job_opening.title if a.job_opening else None,
            "department": a.job_opening.department if a.job_opening else None,
            "employment_type": a.job_opening.employment_type if a.job_opening else "FULL_TIME",
            "stage": a.stage,
            "notes": a.notes,
            "converted_employee_id": a.converted_employee_id,
            "created_at": a.created_at.isoformat(),
        }
        for a in apps
    ]


@router.post("/applications", status_code=status.HTTP_201_CREATED)
def create_application(
    payload: ApplicationCreate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    cand = db.query(Candidate).filter(Candidate.id == payload.candidate_id).first()
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate not found")
    job = db.query(JobOpening).filter(JobOpening.id == payload.job_opening_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job opening not found")

    app_row = Application(
        candidate_id=cand.id,
        job_opening_id=job.id,
        stage="APPLIED",
        notes=payload.notes,
    )
    db.add(app_row)
    db.commit()
    db.refresh(app_row)
    return {"id": app_row.id, "candidate_id": app_row.candidate_id, "job_opening_id": app_row.job_opening_id, "stage": app_row.stage}


@router.patch("/applications/{app_id}/stage")
def update_application_stage(
    app_id: int,
    payload: ApplicationStageUpdate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    stage = payload.stage.strip().upper()
    if stage not in VALID_STAGES:
        raise HTTPException(status_code=400, detail=f"Invalid stage. Allowed: {', '.join(sorted(VALID_STAGES))}")
    app_row = db.query(Application).filter(Application.id == app_id).first()
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    app_row.stage = stage
    if payload.notes is not None:
        app_row.notes = payload.notes
    db.commit()
    db.refresh(app_row)
    return {"id": app_row.id, "stage": app_row.stage}


@router.get("/applications/{app_id}/interviews")
def list_application_interviews(
    app_id: int,
    current_user: User = Depends(require_permission("employee.read.all")),
    db: Session = Depends(get_db),
):
    rows = db.query(Interview).filter(Interview.application_id == app_id).order_by(Interview.scheduled_at.asc()).all()
    return [
        {
            "id": i.id,
            "application_id": i.application_id,
            "interviewer_name": i.interviewer_name,
            "scheduled_at": i.scheduled_at.isoformat(),
            "mode": i.mode,
            "feedback": i.feedback,
            "rating": i.rating,
            "decision": i.decision,
        }
        for i in rows
    ]


@router.post("/applications/{app_id}/interviews", status_code=status.HTTP_201_CREATED)
def schedule_interview(
    app_id: int,
    payload: InterviewCreate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    app_row = db.query(Application).filter(Application.id == app_id).first()
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    interview = Interview(
        application_id=app_id,
        interviewer_name=payload.interviewer_name.strip(),
        scheduled_at=payload.scheduled_at,
        mode=payload.mode.strip().upper(),
        feedback=payload.feedback,
        rating=payload.rating,
        decision=payload.decision.strip().upper(),
    )
    db.add(interview)
    if app_row.stage in ("APPLIED", "SCREENING"):
        app_row.stage = "INTERVIEW"
    db.commit()
    db.refresh(interview)
    return {"id": interview.id, "application_id": interview.application_id, "decision": interview.decision}


@router.post("/applications/{app_id}/convert-to-employee", status_code=status.HTTP_201_CREATED)
def convert_candidate_to_employee(
    app_id: int,
    payload: ConvertToEmployeeRequest,
    request: Request,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    """Convert a SELECTED/OFFERED candidate or intern into an Employee master record with onboarding tasks."""
    app_row = db.query(Application).filter(Application.id == app_id).first()
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    if app_row.converted_employee_id:
        raise HTTPException(status_code=400, detail="Application has already been converted to an employee record.")
    if app_row.stage not in {"SELECTED", "OFFERED"}:
        raise HTTPException(
            status_code=400,
            detail="Candidate must be in SELECTED or OFFERED stage before converting to an employee.",
        )

    clean_emp_id = payload.employee_id.strip()
    clean_emp_num = payload.employee_number.strip()
    norm_email = str(payload.work_email).strip().lower()

    if db.query(Employee).filter(
        (Employee.employee_id == clean_emp_id)
        | (Employee.employee_number == clean_emp_num)
        | (Employee.work_email == norm_email)
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Employee ID, employee number, or work email already exists.",
        )

    cand = app_row.candidate
    job = app_row.job_opening
    emp_status = (payload.employment_status or (job.employment_type if job else "FULL_TIME")).strip().upper()
    dept = (payload.department or (job.department if job else "Operations")).strip()
    default_sched = db.query(WorkSchedule).first()

    emp = Employee(
        employee_id=clean_emp_id,
        employee_number=clean_emp_num,
        name=cand.full_name if cand else clean_emp_id,
        work_email=norm_email,
        department=dept,
        designation=payload.designation.strip(),
        date_of_joining=payload.date_of_joining,
        employment_status=emp_status,
        account_status="ACTIVE",
        token_secret=secrets.token_urlsafe(32),
        assigned_schedule_id=default_sched.id if default_sched else None,
    )
    db.add(emp)
    db.flush()

    app_row.stage = "HIRED"
    app_row.converted_employee_id = emp.employee_id

    db.add(
        EmploymentHistory(
            employee_id=emp.employee_id,
            change_type="JOINED",
            department=emp.department,
            designation=emp.designation,
            employment_status=emp.employment_status,
            effective_date=emp.date_of_joining,
            remarks=f"Converted from recruitment application #{app_row.id}",
            recorded_by_user_id=hr_user.id,
        )
    )

    due = payload.date_of_joining + timedelta(days=7)
    for title, cat in DEFAULT_ONBOARDING_TASKS:
        db.add(
            OnboardingTask(
                employee_id=emp.employee_id,
                application_id=app_row.id,
                task_title=title,
                category=cat,
                status="PENDING",
                due_date=due,
            )
        )

    db.add(
        AuditLog(
            actor=hr_user.username,
            actor_role=hr_user.role,
            action="CANDIDATE_CONVERTED_TO_EMPLOYEE",
            entity_type="EMPLOYEE",
            entity_id=emp.employee_id,
            after_values=f'{{"application_id": {app_row.id}, "employment_status": "{emp.employment_status}"}}',
            reason=f"Converted approved candidate to {emp.employment_status} employee {emp.employee_id}",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()
    return {
        "message": f"Candidate converted to {emp.employment_status} employee {emp.employee_id} with onboarding checklist.",
        "employee_id": emp.employee_id,
        "employment_status": emp.employment_status,
        "onboarding_tasks_created": len(DEFAULT_ONBOARDING_TASKS),
    }


# --- Onboarding Tasks ---
@router.get("/onboarding/tasks")
def list_onboarding_tasks(
    employee_id: Optional[str] = Query(None),
    current_user: User = Depends(require_permission("employee.read.all")),
    db: Session = Depends(get_db),
):
    q = db.query(OnboardingTask)
    if employee_id:
        q = q.filter(OnboardingTask.employee_id == employee_id)
    tasks = q.order_by(OnboardingTask.status.desc(), OnboardingTask.id.asc()).all()
    return [
        {
            "id": t.id,
            "employee_id": t.employee_id,
            "application_id": t.application_id,
            "task_title": t.task_title,
            "category": t.category,
            "status": t.status,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        }
        for t in tasks
    ]


@router.post("/onboarding/tasks", status_code=status.HTTP_201_CREATED)
def create_onboarding_task(
    payload: OnboardingTaskCreate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    task = OnboardingTask(
        employee_id=payload.employee_id,
        application_id=payload.application_id,
        task_title=payload.task_title.strip(),
        category=payload.category.strip().upper(),
        status="PENDING",
        due_date=payload.due_date,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return {"id": task.id, "task_title": task.task_title, "status": task.status}


@router.patch("/onboarding/tasks/{task_id}")
def update_onboarding_task(
    task_id: int,
    payload: OnboardingTaskUpdate,
    hr_user: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    st = payload.status.strip().upper()
    if st not in {"PENDING", "COMPLETED"}:
        raise HTTPException(status_code=400, detail="Status must be PENDING or COMPLETED")
    task = db.query(OnboardingTask).filter(OnboardingTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Onboarding task not found")
    task.status = st
    task.completed_at = datetime.now(timezone.utc) if st == "COMPLETED" else None
    db.commit()
    return {"id": task.id, "status": task.status, "completed_at": task.completed_at.isoformat() if task.completed_at else None}
