"""Phase 10: Employee Asset Management & Exit / Offboarding Clearance APIs.

Payroll and full-and-final salary settlement are explicitly excluded by project scope.
"""
import json
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AssetAssignment,
    AuditLog,
    CompanyAsset,
    Employee,
    EmploymentHistory,
    ExitCase,
    User,
    UserSession,
)
from app.rbac import require_permission

router = APIRouter(tags=["Assets & Exit Management"])

VALID_ASSET_CATEGORIES = {"LAPTOP", "MONITOR", "PHONE", "ID_CARD", "ACCESS_CARD", "PERIPHERAL", "OTHER"}


class AssetCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    asset_tag: str
    category: str
    brand_model: str
    serial_number: Optional[str] = None
    notes: Optional[str] = None


class AssetAssignRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    employee_id: str
    assigned_date: Optional[date] = None
    condition_on_issue: str = "GOOD"


class AssetReturnRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    returned_date: Optional[date] = None
    condition_on_return: str = "GOOD"
    next_status: str = "AVAILABLE"  # AVAILABLE or MAINTENANCE


class ExitCreateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    employee_id: str
    resignation_date: date
    last_working_date: date
    reason: str
    remarks: Optional[str] = None


class ExitClearanceUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    it_access_revoked: Optional[bool] = None
    knowledge_transfer_done: Optional[bool] = None
    hr_exit_interview_done: Optional[bool] = None
    remarks: Optional[str] = None


def _count_unreturned_assets(db: Session, employee_id: str) -> int:
    return (
        db.query(CompanyAsset)
        .filter(
            CompanyAsset.assigned_employee_id == employee_id,
            CompanyAsset.status == "ASSIGNED",
        )
        .count()
    )


def _serialize_asset(a: CompanyAsset) -> dict:
    return {
        "id": a.id,
        "asset_tag": a.asset_tag,
        "category": a.category,
        "brand_model": a.brand_model,
        "serial_number": a.serial_number,
        "status": a.status,
        "assigned_employee_id": a.assigned_employee_id,
        "notes": a.notes,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def _serialize_exit(ec: ExitCase, emp: Optional[Employee], unreturned_count: int) -> dict:
    return {
        "id": ec.id,
        "employee_id": ec.employee_id,
        "employee_name": emp.name if emp else ec.employee_id,
        "department": emp.department if emp else None,
        "resignation_date": ec.resignation_date.isoformat(),
        "last_working_date": ec.last_working_date.isoformat(),
        "reason": ec.reason,
        "status": ec.status,
        "unreturned_assets_count": unreturned_count,
        "assets_cleared": unreturned_count == 0,
        "it_access_revoked": ec.it_access_revoked,
        "knowledge_transfer_done": ec.knowledge_transfer_done,
        "hr_exit_interview_done": ec.hr_exit_interview_done,
        "remarks": ec.remarks,
        "completed_at": ec.completed_at.isoformat() if ec.completed_at else None,
        "created_at": ec.created_at.isoformat() if ec.created_at else None,
    }


# ---------------------------------------------------------------------------
# Asset Management (HR / Super Admin)
# ---------------------------------------------------------------------------
@router.get("/api/hr/assets")
def list_assets(
    status_filter: Optional[str] = None,
    employee_id: Optional[str] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.read.all")),
):
    q = db.query(CompanyAsset)
    if status_filter and status_filter != "ALL":
        q = q.filter(CompanyAsset.status == status_filter.upper())
    if employee_id:
        q = q.filter(CompanyAsset.assigned_employee_id == employee_id)
    return [_serialize_asset(a) for a in q.order_by(CompanyAsset.created_at.desc()).all()]


@router.post("/api/hr/assets", status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    tag = payload.asset_tag.strip().upper()
    cat = payload.category.strip().upper()
    if not tag:
        raise HTTPException(status_code=400, detail="asset_tag is required.")
    if cat not in VALID_ASSET_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Invalid category. Allowed: {sorted(VALID_ASSET_CATEGORIES)}")
    if db.query(CompanyAsset).filter(CompanyAsset.asset_tag == tag).first():
        raise HTTPException(status_code=409, detail=f"Asset tag {tag} already exists.")

    asset = CompanyAsset(
        asset_tag=tag,
        category=cat,
        brand_model=payload.brand_model.strip(),
        serial_number=payload.serial_number.strip() if payload.serial_number else None,
        status="AVAILABLE",
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(asset)
    db.flush()
    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="ASSET_CREATED",
            entity_type="COMPANY_ASSET",
            entity_id=str(asset.id),
            after_values=json.dumps({"asset_tag": tag, "category": cat}),
            reason="Registered new company asset",
        )
    )
    db.commit()
    db.refresh(asset)
    return _serialize_asset(asset)


@router.post("/api/hr/assets/{asset_id}/assign")
def assign_asset(
    asset_id: int,
    payload: AssetAssignRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    asset = db.query(CompanyAsset).filter(CompanyAsset.id == asset_id).with_for_update().first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    if asset.status != "AVAILABLE":
        raise HTTPException(status_code=400, detail=f"Asset is not available (current status: {asset.status}).")

    emp = db.query(Employee).filter(Employee.employee_id == payload.employee_id).first()
    if not emp or emp.account_status != "ACTIVE":
        raise HTTPException(status_code=400, detail="Target employee not found or inactive.")

    issue_date = payload.assigned_date or date.today()
    asset.status = "ASSIGNED"
    asset.assigned_employee_id = emp.employee_id

    assignment = AssetAssignment(
        asset_id=asset.id,
        employee_id=emp.employee_id,
        assigned_date=issue_date,
        condition_on_issue=payload.condition_on_issue.strip() or "GOOD",
        status="ASSIGNED",
        assigned_by_user_id=admin.id,
    )
    db.add(assignment)
    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="ASSET_ASSIGNED",
            entity_type="COMPANY_ASSET",
            entity_id=str(asset.id),
            after_values=json.dumps({"asset_tag": asset.asset_tag, "employee_id": emp.employee_id}),
            reason=f"Assigned asset {asset.asset_tag} to {emp.employee_id}",
        )
    )
    db.commit()
    db.refresh(asset)
    return _serialize_asset(asset)


@router.post("/api/hr/assets/{asset_id}/return")
def return_asset(
    asset_id: int,
    payload: AssetReturnRequest = AssetReturnRequest(),
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    asset = db.query(CompanyAsset).filter(CompanyAsset.id == asset_id).with_for_update().first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    if asset.status != "ASSIGNED":
        raise HTTPException(status_code=400, detail="Asset is not currently assigned.")

    next_status = payload.next_status.upper().strip()
    if next_status not in {"AVAILABLE", "MAINTENANCE", "RETIRED"}:
        raise HTTPException(status_code=400, detail="Invalid next_status.")

    prev_emp = asset.assigned_employee_id
    ret_date = payload.returned_date or date.today()

    active_asgn = (
        db.query(AssetAssignment)
        .filter(AssetAssignment.asset_id == asset.id, AssetAssignment.status == "ASSIGNED")
        .order_by(AssetAssignment.id.desc())
        .first()
    )
    if active_asgn:
        active_asgn.status = "RETURNED"
        active_asgn.returned_date = ret_date
        active_asgn.condition_on_return = payload.condition_on_return.strip() or "GOOD"
        active_asgn.returned_by_user_id = admin.id

    asset.status = next_status
    asset.assigned_employee_id = None

    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="ASSET_RETURNED",
            entity_type="COMPANY_ASSET",
            entity_id=str(asset.id),
            before_values=json.dumps({"assigned_employee_id": prev_emp}),
            after_values=json.dumps({"status": next_status, "condition": payload.condition_on_return}),
            reason=f"Asset {asset.asset_tag} returned by {prev_emp}",
        )
    )
    db.commit()
    db.refresh(asset)
    return _serialize_asset(asset)


@router.get("/api/me/assets")
def get_my_assigned_assets(
    current_user: User = Depends(require_permission("employee.read.self")),
    db: Session = Depends(get_db),
):
    emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    if not emp:
        return []
    assets = (
        db.query(CompanyAsset)
        .filter(CompanyAsset.assigned_employee_id == emp.employee_id, CompanyAsset.status == "ASSIGNED")
        .order_by(CompanyAsset.id.desc())
        .all()
    )
    return [_serialize_asset(a) for a in assets]


# ---------------------------------------------------------------------------
# Exit & Offboarding Management (HR / Super Admin)
# ---------------------------------------------------------------------------
@router.get("/api/hr/exits")
def list_exit_cases(
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.read.all")),
):
    q = db.query(ExitCase)
    if status_filter and status_filter != "ALL":
        q = q.filter(ExitCase.status == status_filter.upper())
    cases = q.order_by(ExitCase.created_at.desc()).all()
    emp_map = {e.employee_id: e for e in db.query(Employee).all()}
    return [
        _serialize_exit(ec, emp_map.get(ec.employee_id), _count_unreturned_assets(db, ec.employee_id))
        for ec in cases
    ]


@router.post("/api/hr/exits", status_code=status.HTTP_201_CREATED)
def initiate_exit_case(
    payload: ExitCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    emp = db.query(Employee).filter(Employee.employee_id == payload.employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")
    if payload.last_working_date < payload.resignation_date:
        raise HTTPException(status_code=400, detail="last_working_date cannot be before resignation_date.")
    if emp.date_of_joining and payload.last_working_date < emp.date_of_joining:
        raise HTTPException(status_code=400, detail="last_working_date cannot be before date_of_joining.")

    existing_active = (
        db.query(ExitCase)
        .filter(ExitCase.employee_id == emp.employee_id, ExitCase.status == "CLEARANCE_PENDING")
        .first()
    )
    if existing_active:
        raise HTTPException(status_code=409, detail="An active exit case already exists for this employee.")

    unreturned = _count_unreturned_assets(db, emp.employee_id)
    ec = ExitCase(
        employee_id=emp.employee_id,
        resignation_date=payload.resignation_date,
        last_working_date=payload.last_working_date,
        reason=payload.reason.strip(),
        status="CLEARANCE_PENDING",
        assets_cleared=(unreturned == 0),
        remarks=payload.remarks.strip() if payload.remarks else None,
        initiated_by_user_id=admin.id,
    )
    db.add(ec)
    db.flush()
    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="EXIT_INITIATED",
            entity_type="EXIT_CASE",
            entity_id=str(ec.id),
            after_values=json.dumps({"employee_id": emp.employee_id, "last_working_date": ec.last_working_date.isoformat()}),
            reason=ec.reason,
        )
    )
    db.commit()
    db.refresh(ec)
    return _serialize_exit(ec, emp, unreturned)


@router.patch("/api/hr/exits/{exit_id}/clearance")
def update_exit_clearance(
    exit_id: int,
    payload: ExitClearanceUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    ec = db.query(ExitCase).filter(ExitCase.id == exit_id).with_for_update().first()
    if not ec:
        raise HTTPException(status_code=404, detail="Exit case not found.")
    if ec.status != "CLEARANCE_PENDING":
        raise HTTPException(status_code=400, detail=f"Cannot modify exit case in status {ec.status}.")

    if payload.it_access_revoked is not None:
        ec.it_access_revoked = payload.it_access_revoked
    if payload.knowledge_transfer_done is not None:
        ec.knowledge_transfer_done = payload.knowledge_transfer_done
    if payload.hr_exit_interview_done is not None:
        ec.hr_exit_interview_done = payload.hr_exit_interview_done
    if payload.remarks is not None:
        ec.remarks = payload.remarks.strip()

    unreturned = _count_unreturned_assets(db, ec.employee_id)
    ec.assets_cleared = (unreturned == 0)

    db.commit()
    db.refresh(ec)
    emp = db.query(Employee).filter(Employee.employee_id == ec.employee_id).first()
    return _serialize_exit(ec, emp, unreturned)


@router.post("/api/hr/exits/{exit_id}/complete")
def complete_exit_case(
    exit_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission("employee.write")),
):
    ec = db.query(ExitCase).filter(ExitCase.id == exit_id).with_for_update().first()
    if not ec:
        raise HTTPException(status_code=404, detail="Exit case not found.")
    if ec.status != "CLEARANCE_PENDING":
        raise HTTPException(status_code=400, detail=f"Exit case is already {ec.status}.")

    unreturned = _count_unreturned_assets(db, ec.employee_id)
    if unreturned > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot complete exit: employee still has {unreturned} unreturned company asset(s).",
        )
    if not (ec.it_access_revoked and ec.knowledge_transfer_done and ec.hr_exit_interview_done):
        raise HTTPException(
            status_code=400,
            detail="Cannot complete exit: IT access revocation, knowledge transfer, and HR exit interview must all be cleared.",
        )

    emp = db.query(Employee).filter(Employee.employee_id == ec.employee_id).with_for_update().first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    now_utc = datetime.now(timezone.utc)
    ec.assets_cleared = True
    ec.status = "COMPLETED"
    ec.completed_by_user_id = admin.id
    ec.completed_at = now_utc

    emp.date_of_exit = ec.last_working_date
    emp.employment_status = "EXITED"
    emp.account_status = "INACTIVE"

    # Immediately revoke linked user login access and active sessions
    revoked_sessions = 0
    if emp.user_id:
        linked_user = db.query(User).filter(User.id == emp.user_id).with_for_update().first()
        if linked_user:
            linked_user.account_status = "INACTIVE"
            linked_user.token_version = (linked_user.token_version or 1) + 1
            active_sessions = (
                db.query(UserSession)
                .filter(UserSession.user_id == linked_user.id, UserSession.revoked_at.is_(None))
                .all()
            )
            for s in active_sessions:
                s.revoked_at = now_utc
                revoked_sessions += 1

    db.add(
        EmploymentHistory(
            employee_id=emp.employee_id,
            change_type="EXIT",
            department=emp.department,
            designation=emp.designation,
            employment_status="EXITED",
            effective_date=ec.last_working_date,
            remarks=f"Exit completed (Case #{ec.id}): {ec.reason}",
            recorded_by_user_id=admin.id,
        )
    )
    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="EXIT_COMPLETED",
            entity_type="EXIT_CASE",
            entity_id=str(ec.id),
            after_values=json.dumps({
                "employee_id": emp.employee_id,
                "date_of_exit": ec.last_working_date.isoformat(),
                "revoked_sessions": revoked_sessions,
            }),
            reason="Employee offboarding completed and account deactivated",
        )
    )
    db.commit()
    db.refresh(ec)
    return _serialize_exit(ec, emp, 0)
