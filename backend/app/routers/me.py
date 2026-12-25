"""Authenticated Employee Self-Service (/api/me) and Manager Team-Scoped APIs.

Every /api/me/* endpoint derives identity strictly from the authenticated user's
linked Employee row (employees.user_id == current_user.id). Client-supplied
employee_id values are never accepted to determine ownership.
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, EmailStr
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import (
    AttendanceRecord,
    AuditLog,
    Employee,
    EmployeeEducationRecord,
    EmployeeEmergencyContact,
    EmployeePreviousEmployment,
    EmployeeProfileDetail,
    EmploymentHistory,
    LeaveRequest,
    User,
)
from app.rbac import require_permission
from app.routers.auth import get_client_ip
from app.schemas import CheckInRequest
from app.services.analytics_service import AnalyticsService
from app.services.attendance_service import (
    AttendanceService,
    get_company_tz,
    get_current_company_date_and_time,
)
from app.services.event_service import broadcaster
from app.services.leave_service import LeaveService

router = APIRouter(prefix="/api/me", tags=["Employee Self-Service"])


class SelfProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    phone_number: Optional[str] = None
    personal_email: Optional[EmailStr] = None
    current_address: Optional[str] = None
    permanent_address: Optional[str] = None
    blood_group: Optional[str] = None
    bio: Optional[str] = None


def _require_linked_employee(current_user: User, db: Session) -> Employee:
    emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    if not emp:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No linked employee record found for this account. Please contact HR.",
        )
    if emp.account_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your employee profile is inactive. Please contact HR.",
        )
    return emp


@router.get("/dashboard")
def get_my_dashboard(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    current_user: User = Depends(require_permission("employee.read.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    AttendanceService.auto_checkout_overdue_records(db, employee_id=emp.employee_id)

    curr_date, _ = get_current_company_date_and_time()
    tz = get_company_tz()
    end = end_date or curr_date
    start = start_date or end.replace(day=1)
    if start > end:
        raise HTTPException(status_code=400, detail="start_date cannot be after end_date")

    records = (
        db.query(AttendanceRecord)
        .filter(
            AttendanceRecord.employee_id == emp.employee_id,
            AttendanceRecord.attendance_date >= start,
            AttendanceRecord.attendance_date <= end,
        )
        .order_by(AttendanceRecord.attendance_date.desc())
        .all()
    )

    today_rec = (
        db.query(AttendanceRecord)
        .filter(
            AttendanceRecord.employee_id == emp.employee_id,
            AttendanceRecord.attendance_date == curr_date,
        )
        .first()
    )

    present_days = sum(1 for r in records if r.attendance_classification in ["PRESENT", "HALF_DAY"])
    full_days = sum(1 for r in records if r.attendance_classification == "PRESENT" and r.day_type == "FULL_DAY")
    half_days = sum(1 for r in records if r.attendance_classification == "HALF_DAY" or r.day_type == "HALF_DAY")
    absence_days = sum(1 for r in records if r.attendance_classification in ["ABSENT", "ON_LEAVE"])
    late_arrivals = sum(1 for r in records if r.is_late)
    missing_checkouts = sum(1 for r in records if r.is_incomplete)

    hours_list = [
        r.recorded_working_duration
        for r in records
        if r.recorded_working_duration is not None and r.recorded_working_duration > 0
    ]
    total_hours = round(sum(hours_list), 2)
    avg_hours = round(total_hours / len(hours_list), 2) if hours_list else 0.0

    leaves = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.employee_id == emp.employee_id,
            LeaveRequest.start_date <= end,
            LeaveRequest.end_date >= start,
        )
        .order_by(LeaveRequest.created_at.desc())
        .all()
    )

    calendar_days = AnalyticsService.get_employee_monthly_calendar(
        db=db,
        employee_id=emp.employee_id,
        year=end.year,
        month=end.month,
    )

    today_dict = None
    if today_rec:
        today_dict = {
            "id": today_rec.id,
            "status": today_rec.attendance_classification,
            "day_type": today_rec.day_type,
            "check_in": today_rec.check_in_timestamp.astimezone(tz).strftime("%I:%M %p") if today_rec.check_in_timestamp else None,
            "check_out": today_rec.check_out_timestamp.astimezone(tz).strftime("%I:%M %p") if today_rec.check_out_timestamp else None,
            "is_checked_in": bool(today_rec.check_in_timestamp),
            "is_checked_out": bool(today_rec.check_out_timestamp),
            "duration": today_rec.recorded_working_duration,
            "is_late": today_rec.is_late,
        }

    return {
        "profile": {
            "employee_id": emp.employee_id,
            "employee_number": emp.employee_number,
            "name": emp.name,
            "work_email": emp.work_email,
            "department": emp.department,
            "designation": emp.designation,
            "date_of_joining": emp.date_of_joining.isoformat() if emp.date_of_joining else None,
            "employment_status": emp.employment_status,
            "account_status": emp.account_status,
            "weekly_off_days": emp.weekly_off_days,
            "schedule": emp.schedule.schedule_name if emp.schedule else "Standard Shift",
        },
        "today_record": today_dict,
        "kpis": {
            "recorded_present_days": present_days,
            "full_days": full_days,
            "half_days": half_days,
            "absence_records": absence_days,
            "cl_requests": sum(1 for l in leaves if l.leave_type == "CL"),
            "medical_requests": sum(1 for l in leaves if l.leave_type == "MEDICAL"),
            "approved_leaves": sum(1 for l in leaves if l.status == "APPROVED"),
            "pending_leaves": sum(1 for l in leaves if l.status == "PENDING"),
            "rejected_leaves": sum(1 for l in leaves if l.status == "REJECTED"),
            "total_working_hours": total_hours,
            "average_daily_working_hours": avg_hours,
            "late_arrivals": late_arrivals,
            "missing_check_outs": missing_checkouts,
        },
        "attendance_history": [
            {
                "id": r.id,
                "date": r.attendance_date.isoformat(),
                "status": r.attendance_classification,
                "day_type": r.day_type,
                "check_in": r.check_in_timestamp.isoformat() if r.check_in_timestamp else None,
                "check_out": r.check_out_timestamp.isoformat() if r.check_out_timestamp else None,
                "duration": r.recorded_working_duration,
                "is_late": r.is_late,
                "is_incomplete": r.is_incomplete,
            }
            for r in records
        ],
        "leave_history": [
            {
                "id": l.id,
                "leave_type": l.leave_type,
                "start_date": l.start_date.isoformat(),
                "end_date": l.end_date.isoformat(),
                "status": l.status,
                "reason": l.reason,
                "remarks": l.decision_remarks or l.rejection_reason,
                "submitted_at": l.created_at.isoformat(),
            }
            for l in leaves
        ],
        "calendar": calendar_days,
    }


@router.get("/profile")
def get_my_profile(
    current_user: User = Depends(require_permission("employee.read.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    detail = db.query(EmployeeProfileDetail).filter(EmployeeProfileDetail.employee_id == emp.employee_id).first()
    contacts = db.query(EmployeeEmergencyContact).filter(EmployeeEmergencyContact.employee_id == emp.employee_id).all()
    education = db.query(EmployeeEducationRecord).filter(EmployeeEducationRecord.employee_id == emp.employee_id).all()
    prev_emp = db.query(EmployeePreviousEmployment).filter(EmployeePreviousEmployment.employee_id == emp.employee_id).all()
    history = (
        db.query(EmploymentHistory)
        .filter(EmploymentHistory.employee_id == emp.employee_id)
        .order_by(EmploymentHistory.effective_date.desc())
        .all()
    )

    return {
        "employee": {
            "employee_id": emp.employee_id,
            "employee_number": emp.employee_number,
            "name": emp.name,
            "work_email": emp.work_email,
            "department": emp.department,
            "designation": emp.designation,
            "date_of_joining": emp.date_of_joining.isoformat() if emp.date_of_joining else None,
            "employment_status": emp.employment_status,
            "weekly_off_days": emp.weekly_off_days,
            "schedule": emp.schedule.schedule_name if emp.schedule else "Standard Shift",
        },
        "profile_details": {
            "phone_number": detail.phone_number if detail else None,
            "personal_email": detail.personal_email if detail else None,
            "date_of_birth": detail.date_of_birth.isoformat() if (detail and detail.date_of_birth) else None,
            "gender": detail.gender if detail else None,
            "current_address": detail.current_address if detail else None,
            "permanent_address": detail.permanent_address if detail else None,
            "blood_group": detail.blood_group if detail else None,
            "bio": detail.bio if detail else None,
        },
        "emergency_contacts": [
            {
                "id": c.id,
                "contact_name": c.contact_name,
                "relationship_type": c.relationship_type,
                "phone_number": c.phone_number,
                "alternate_phone": c.alternate_phone,
                "is_primary": c.is_primary,
            }
            for c in contacts
        ],
        "education_records": [
            {
                "id": e.id,
                "qualification": e.qualification,
                "institution": e.institution,
                "field_of_study": e.field_of_study,
                "graduation_year": e.graduation_year,
                "verification_status": e.verification_status,
            }
            for e in education
        ],
        "previous_employment": [
            {
                "id": p.id,
                "employer_name": p.employer_name,
                "designation": p.designation,
                "start_date": p.start_date.isoformat() if p.start_date else None,
                "end_date": p.end_date.isoformat() if p.end_date else None,
                "verification_status": p.verification_status,
            }
            for p in prev_emp
        ],
        "employment_history": [
            {
                "id": h.id,
                "change_type": h.change_type,
                "department": h.department,
                "designation": h.designation,
                "employment_status": h.employment_status,
                "effective_date": h.effective_date.isoformat(),
                "remarks": h.remarks,
            }
            for h in history
        ],
    }


@router.patch("/profile")
def update_my_profile(
    payload: SelfProfileUpdate,
    request: Request,
    current_user: User = Depends(require_permission("employee.update.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    detail = db.query(EmployeeProfileDetail).filter(EmployeeProfileDetail.employee_id == emp.employee_id).first()
    if not detail:
        detail = EmployeeProfileDetail(employee_id=emp.employee_id)
        db.add(detail)

    allowed_updates = payload.model_dump(exclude_unset=True)
    for field, val in allowed_updates.items():
        setattr(detail, field, val)

    db.add(
        AuditLog(
            actor=current_user.username,
            actor_role=current_user.role,
            action="SELF_PROFILE_UPDATED",
            entity_type="EMPLOYEE",
            entity_id=emp.employee_id,
            reason=f"Updated self-service profile fields: {', '.join(sorted(allowed_updates.keys()))}",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()
    return {"message": "Profile updated successfully."}


@router.post("/attendance/check-in")
async def my_check_in(
    payload: CheckInRequest = CheckInRequest(),
    current_user: User = Depends(require_permission("attendance.read.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    record = AttendanceService.process_check_in(db, emp, payload.day_type)
    await broadcaster.broadcast("CHECK_IN", {
        "employee_id": emp.employee_id,
        "name": emp.name,
        "department": emp.department,
        "time": record.check_in_timestamp.isoformat() if record.check_in_timestamp else None,
        "is_late": record.is_late,
    })
    return {
        "message": "Check-in successful",
        "employee_id": emp.employee_id,
        "check_in_time": record.check_in_timestamp,
        "is_late": record.is_late,
        "status": record.attendance_classification,
    }


@router.post("/attendance/check-out")
async def my_check_out(
    current_user: User = Depends(require_permission("attendance.read.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    record = AttendanceService.process_check_out(db, emp)
    await broadcaster.broadcast("CHECK_OUT", {
        "employee_id": emp.employee_id,
        "name": emp.name,
        "department": emp.department,
        "time": record.check_out_timestamp.isoformat() if record.check_out_timestamp else None,
        "duration": record.recorded_working_duration,
    })
    return {
        "message": "Check-out successful",
        "employee_id": emp.employee_id,
        "check_out_time": record.check_out_timestamp,
        "recorded_working_duration": record.recorded_working_duration,
        "is_early_departure": record.is_early_departure,
    }


@router.post("/leaves")
async def submit_my_leave(
    leave_type: str = Form(...),
    start_date: date = Form(...),
    end_date: date = Form(...),
    reason: str = Form(...),
    document: Optional[UploadFile] = File(None),
    current_user: User = Depends(require_permission("leave.submit.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    leave_req = LeaveService.create_leave_request(
        db=db,
        employee=emp,
        leave_type=leave_type,
        start_date=start_date,
        end_date=end_date,
        reason=reason,
        attachment_file=document,
    )
    await broadcaster.broadcast("LEAVE_REQUEST_SUBMITTED", {
        "request_id": leave_req.id,
        "employee_id": emp.employee_id,
        "name": emp.name,
        "leave_type": leave_req.leave_type,
    })
    return {
        "message": "Leave request submitted successfully with status Pending",
        "request_id": leave_req.id,
        "status": leave_req.status,
    }


@router.get("/leave-balances")
def get_my_leave_balances(
    year: Optional[int] = None,
    current_user: User = Depends(require_permission("employee.read.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    return LeaveService.get_employee_balances(db, emp.employee_id, year)


class SelfLeaveCancelRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reason: Optional[str] = None


@router.post("/leaves/{request_id}/cancel")
async def cancel_my_leave(
    request_id: int,
    payload: SelfLeaveCancelRequest = SelfLeaveCancelRequest(),
    current_user: User = Depends(require_permission("leave.submit.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    leave_req = LeaveService.cancel_leave_request(
        db=db,
        request_id=request_id,
        actor_user=current_user,
        reason=payload.reason,
        restrict_employee_id=emp.employee_id,
    )
    await broadcaster.broadcast("LEAVE_DECISION", {
        "request_id": leave_req.id,
        "employee_id": emp.employee_id,
        "status": leave_req.status,
    })
    return {
        "message": "Leave request cancelled.",
        "request_id": leave_req.id,
        "status": leave_req.status,
    }


@router.get("/team")
def get_my_assigned_team(
    current_user: User = Depends(require_permission("employee.read.team")),
    db: Session = Depends(get_db),
):
    """Manager-scoped endpoint returning ONLY direct reports assigned via manager_employee_id."""
    manager_emp = _require_linked_employee(current_user, db)
    team = (
        db.query(Employee)
        .filter(Employee.manager_employee_id == manager_emp.employee_id)
        .order_by(Employee.employee_id.asc())
        .all()
    )
    return [
        {
            "employee_id": e.employee_id,
            "name": e.name,
            "work_email": e.work_email,
            "department": e.department,
            "designation": e.designation,
            "account_status": e.account_status,
            "employment_status": e.employment_status,
        }
        for e in team
    ]


class EmergencyContactCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contact_name: str
    relationship_type: str
    phone_number: str
    alternate_phone: Optional[str] = None
    is_primary: bool = True


class EducationCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    qualification: str
    institution: str
    field_of_study: Optional[str] = None
    graduation_year: Optional[int] = None


class PreviousEmploymentCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    employer_name: str
    designation: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None


@router.post("/emergency-contacts", status_code=status.HTTP_201_CREATED)
def add_my_emergency_contact(
    payload: EmergencyContactCreate,
    current_user: User = Depends(require_permission("employee.update.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    contact = EmployeeEmergencyContact(
        employee_id=emp.employee_id,
        contact_name=payload.contact_name.strip(),
        relationship_type=payload.relationship_type.strip(),
        phone_number=payload.phone_number.strip(),
        alternate_phone=payload.alternate_phone.strip() if payload.alternate_phone else None,
        is_primary=payload.is_primary,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return {"id": contact.id, "contact_name": contact.contact_name, "relationship_type": contact.relationship_type, "phone_number": contact.phone_number}


@router.delete("/emergency-contacts/{contact_id}")
def delete_my_emergency_contact(
    contact_id: int,
    current_user: User = Depends(require_permission("employee.update.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    contact = (
        db.query(EmployeeEmergencyContact)
        .filter(
            EmployeeEmergencyContact.id == contact_id,
            EmployeeEmergencyContact.employee_id == emp.employee_id,
        )
        .first()
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency contact not found")
    db.delete(contact)
    db.commit()
    return {"message": "Emergency contact removed."}


@router.post("/education", status_code=status.HTTP_201_CREATED)
def add_my_education(
    payload: EducationCreate,
    current_user: User = Depends(require_permission("employee.update.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    rec = EmployeeEducationRecord(
        employee_id=emp.employee_id,
        qualification=payload.qualification.strip(),
        institution=payload.institution.strip(),
        field_of_study=payload.field_of_study.strip() if payload.field_of_study else None,
        graduation_year=payload.graduation_year,
        verification_status="PENDING",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "qualification": rec.qualification, "institution": rec.institution, "verification_status": rec.verification_status}


@router.post("/previous-employment", status_code=status.HTTP_201_CREATED)
def add_my_previous_employment(
    payload: PreviousEmploymentCreate,
    current_user: User = Depends(require_permission("employee.update.self")),
    db: Session = Depends(get_db),
):
    emp = _require_linked_employee(current_user, db)
    rec = EmployeePreviousEmployment(
        employee_id=emp.employee_id,
        employer_name=payload.employer_name.strip(),
        designation=payload.designation.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        verification_status="PENDING",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "employer_name": rec.employer_name, "designation": rec.designation, "verification_status": rec.verification_status}
