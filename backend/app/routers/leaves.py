from datetime import date
from typing import Optional, List
from fastapi import APIRouter, Depends, Form, File, UploadFile, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import LeaveRequest, Employee, User, AttendanceAttachment, LeavePolicy
from app.schemas import LeaveDecisionRequest
from app.auth import get_employee_by_token, get_current_admin
from app.rbac import normalize_role, require_permission, require_any_permission
from app.services.leave_service import LeaveService
from app.services.event_service import broadcaster

router = APIRouter(prefix="/api/leaves", tags=["Leaves"])

@router.post("/portal/{token}/submit")
async def submit_leave(
    token: str,
    leave_type: str = Form(...),
    start_date: date = Form(...),
    end_date: date = Form(...),
    reason: str = Form(...),
    document: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db)
):
    employee = get_employee_by_token(token, db)
    leave_req = LeaveService.create_leave_request(
        db=db,
        employee=employee,
        leave_type=leave_type,
        start_date=start_date,
        end_date=end_date,
        reason=reason,
        attachment_file=document
    )

    await broadcaster.broadcast("LEAVE_REQUEST_SUBMITTED", {
        "request_id": leave_req.id,
        "employee_id": employee.employee_id,
        "name": employee.name,
        "leave_type": leave_req.leave_type
    })

    return {
        "message": "Leave request submitted successfully with status Pending",
        "request_id": leave_req.id,
        "status": leave_req.status
    }

@router.get("")
def list_leaves(
    status_filter: Optional[str] = None,
    department: Optional[str] = None,
    employee_id: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_any_permission("leave.approve", "audit.read"))
):
    query = db.query(LeaveRequest, Employee).join(
        Employee, LeaveRequest.employee_id == Employee.employee_id
    )

    if status_filter and status_filter != "ALL":
        query = query.filter(LeaveRequest.status == status_filter)
    if department and department != "ALL":
        query = query.filter(Employee.department == department)
    if employee_id:
        query = query.filter(LeaveRequest.employee_id == employee_id)
    if start_date:
        query = query.filter(LeaveRequest.start_date >= start_date)
    if end_date:
        query = query.filter(LeaveRequest.end_date <= end_date)

    viewer_role = normalize_role(admin.role)
    user_roles_by_id = {u.id: normalize_role(u.role) for u in db.query(User.id, User.role).all()}

    items = []
    for l_req, emp in query.order_by(LeaveRequest.created_at.desc()).all():
        requester_role = user_roles_by_id.get(emp.user_id, "EMPLOYEE") if emp.user_id else "EMPLOYEE"
        requires_super_admin = requester_role in ("MANAGER", "HR_ADMIN")
        is_self = bool(emp.user_id and emp.user_id == admin.id)
        can_decide = (
            viewer_role == "SUPER_ADMIN"
            or (viewer_role in ("HR_ADMIN", "MANAGER") and not requires_super_admin and not is_self)
        )
        attachments = [
            {
                "id": att.id,
                "original_filename": att.original_filename,
                "file_size": att.file_size,
                "mime_type": att.mime_type
            }
            for att in l_req.attachments
        ]
        items.append({
            "id": l_req.id,
            "employee_id": emp.employee_id,
            "employee_name": emp.name,
            "department": emp.department,
            "requester_role": requester_role,
            "requires_super_admin_approval": requires_super_admin,
            "can_decide": can_decide,
            "leave_type": l_req.leave_type,
            "start_date": l_req.start_date,
            "end_date": l_req.end_date,
            "reason": l_req.reason,
            "status": l_req.status,
            "decision_remarks": l_req.decision_remarks,
            "rejection_reason": l_req.rejection_reason,
            "created_at": l_req.created_at,
            "attachments": attachments
        })

    return items

@router.post("/{request_id}/decision")
async def process_leave_decision(
    request_id: int,
    payload: LeaveDecisionRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("leave.approve"))
):
    leave_req = LeaveService.process_decision(
        db=db,
        request_id=request_id,
        admin_user=admin,
        status_choice=payload.status,
        remarks=payload.decision_remarks,
        rejection_reason=payload.rejection_reason
    )

    await broadcaster.broadcast("LEAVE_DECISION", {
        "request_id": leave_req.id,
        "employee_id": leave_req.employee_id,
        "status": leave_req.status
    })

    return {
        "message": f"Leave request marked as {leave_req.status}",
        "request_id": leave_req.id,
        "status": leave_req.status
    }


class LeavePolicyUpsert(BaseModel):
    model_config = ConfigDict(extra="ignore")
    leave_type: str
    name: str
    annual_quota: float
    carry_forward_limit: float = 0.0
    requires_document: bool = False


class LeaveBalanceAdjustRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    leave_type: str
    year: int
    days_delta: float
    remarks: str = "HR adjustment"


class LeaveCancelRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reason: Optional[str] = None


@router.get("/policies")
def list_leave_policies(
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("leave.approve")),
):
    policies = LeaveService.ensure_default_policies(db)
    db.commit()
    return [
        {
            "id": p.id,
            "leave_type": p.leave_type,
            "name": p.name,
            "annual_quota": p.annual_quota,
            "carry_forward_limit": p.carry_forward_limit,
            "requires_document": p.requires_document,
            "is_active": p.is_active,
        }
        for p in policies
    ]


@router.post("/policies")
def upsert_leave_policy(
    payload: LeavePolicyUpsert,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    code = payload.leave_type.upper().strip()
    if code not in ["CL", "MEDICAL"]:
        raise HTTPException(status_code=400, detail="Only CL and MEDICAL leave policies are supported.")
    if payload.annual_quota < 0:
        raise HTTPException(status_code=400, detail="annual_quota cannot be negative.")
    pol = db.query(LeavePolicy).filter(LeavePolicy.leave_type == code).first()
    if not pol:
        pol = LeavePolicy(leave_type=code, name=payload.name.strip())
        db.add(pol)
    pol.name = payload.name.strip()
    pol.annual_quota = payload.annual_quota
    pol.carry_forward_limit = max(0.0, payload.carry_forward_limit)
    pol.requires_document = bool(payload.requires_document)
    db.commit()
    db.refresh(pol)
    return {
        "id": pol.id,
        "leave_type": pol.leave_type,
        "name": pol.name,
        "annual_quota": pol.annual_quota,
        "carry_forward_limit": pol.carry_forward_limit,
        "requires_document": pol.requires_document,
    }


@router.get("/balances/{employee_id}")
def get_employee_leave_balances(
    employee_id: str,
    year: Optional[int] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.read.all")),
):
    emp = db.query(Employee).filter(Employee.employee_id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")
    return LeaveService.get_employee_balances(db, employee_id, year)


@router.post("/balances/{employee_id}/adjust")
def adjust_employee_leave_balance(
    employee_id: str,
    payload: LeaveBalanceAdjustRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    return LeaveService.adjust_employee_balance(
        db=db,
        employee_id=employee_id,
        leave_type=payload.leave_type,
        year=payload.year,
        days_delta=payload.days_delta,
        remarks=payload.remarks,
        admin_user=admin,
    )


@router.post("/{request_id}/cancel")
async def cancel_leave_as_admin(
    request_id: int,
    payload: LeaveCancelRequest = LeaveCancelRequest(),
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("leave.approve")),
):
    leave_req = LeaveService.cancel_leave_request(
        db=db,
        request_id=request_id,
        actor_user=admin,
        reason=payload.reason,
        restrict_employee_id=None,
    )
    await broadcaster.broadcast("LEAVE_DECISION", {
        "request_id": leave_req.id,
        "employee_id": leave_req.employee_id,
        "status": leave_req.status,
    })
    return {
        "message": "Leave request cancelled.",
        "request_id": leave_req.id,
        "status": leave_req.status,
    }
