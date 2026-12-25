"""Phase 12: Role- & Owner-Scoped In-App Notifications API."""
import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import (
    AuditLog,
    Employee,
    EmployeeDocument,
    EmployeeEmergencyContact,
    EmployeeProfileDetail,
    Notification,
    User,
)
from app.rbac import require_permission

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


def create_notification(
    db: Session,
    recipient_role: str,
    event_type: str,
    title: str,
    message: str,
    recipient_id: Optional[str] = None,
    related_entity_type: Optional[str] = None,
    related_entity_id: Optional[str] = None,
) -> Notification:
    notif = Notification(
        recipient_role=recipient_role.upper(),
        recipient_id=recipient_id,
        event_type=event_type.upper(),
        title=title[:200],
        message=message,
        related_entity_type=related_entity_type,
        related_entity_id=str(related_entity_id) if related_entity_id is not None else None,
        is_read=False,
    )
    db.add(notif)
    return notif


def _scoped_query(db: Session, current_user: User):
    role = (current_user.role or "").strip().upper()
    linked_emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    emp_id = linked_emp.employee_id if linked_emp else None

    if role == "EMPLOYEE":
        if not emp_id:
            return db.query(Notification).filter(Notification.id == -1)
        return db.query(Notification).filter(
            Notification.recipient_role == "EMPLOYEE",
            Notification.recipient_id == emp_id,
        )

    # HR/Admin/Manager/Auditor receive ADMIN notifications plus any personal employee notifications
    if emp_id:
        return db.query(Notification).filter(
            or_(
                Notification.recipient_role == "ADMIN",
                (Notification.recipient_role == "EMPLOYEE") & (Notification.recipient_id == emp_id),
            )
        )
    return db.query(Notification).filter(Notification.recipient_role == "ADMIN")


@router.get("")
def list_my_notifications(
    limit: int = 30,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    safe_limit = max(1, min(limit, 100))
    q = _scoped_query(db, current_user)
    unread_count = q.filter(Notification.is_read == False).count()
    rows = q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(safe_limit).all()
    return {
        "unread_count": unread_count,
        "items": [
            {
                "id": n.id,
                "event_type": n.event_type,
                "title": n.title,
                "message": n.message,
                "related_entity_type": n.related_entity_type,
                "related_entity_id": n.related_entity_id,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in rows
        ],
    }


@router.post("/{notif_id}/read")
def mark_notification_read(
    notif_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notif = _scoped_query(db, current_user).filter(Notification.id == notif_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")
    notif.is_read = True
    db.commit()
    return {"message": "Notification marked as read.", "id": notif.id}


@router.post("/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updated = _scoped_query(db, current_user).filter(Notification.is_read == False).update(
        {Notification.is_read: True}, synchronize_session=False
    )
    db.commit()
    return {"message": "All notifications marked as read.", "updated_count": updated}


REQUIRED_DOC_CATEGORIES = ["ID_PROOF", "EDUCATION"]


class SendNotificationRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    target_mode: str = "SINGLE"  # SINGLE or ALL
    employee_id: Optional[str] = None
    title: str
    message: str


@router.post("/remind-incomplete")
def remind_incomplete_profile_and_docs(
    admin: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    """Send personalized reminder notifications to all active employees with incomplete profile or missing required docs."""
    active_emps = db.query(Employee).filter(Employee.account_status == "ACTIVE").order_by(Employee.employee_id.asc()).all()
    profiles = {p.employee_id: p for p in db.query(EmployeeProfileDetail).all()}
    contact_counts: dict[str, int] = {}
    for (eid,) in db.query(EmployeeEmergencyContact.employee_id).all():
        contact_counts[eid] = contact_counts.get(eid, 0) + 1

    uploaded_cats_by_emp: dict[str, set[str]] = {}
    for d in db.query(EmployeeDocument).filter(EmployeeDocument.verification_status != "REJECTED").all():
        uploaded_cats_by_emp.setdefault(d.employee_id, set()).add(d.category)

    reminded_ids = []
    for emp in active_emps:
        prof = profiles.get(emp.employee_id)
        missing_parts = []
        if not (
            prof
            and prof.phone_number and prof.phone_number.strip()
            and prof.personal_email and prof.personal_email.strip()
            and prof.current_address and prof.current_address.strip()
        ):
            missing_parts.append("personal profile details")
        if contact_counts.get(emp.employee_id, 0) == 0:
            missing_parts.append("emergency contact")
        missing_docs = [c for c in REQUIRED_DOC_CATEGORIES if c not in uploaded_cats_by_emp.get(emp.employee_id, set())]
        if missing_docs:
            missing_parts.append(f"required documents ({', '.join(missing_docs)})")

        if missing_parts:
            create_notification(
                db=db,
                recipient_role="EMPLOYEE",
                recipient_id=emp.employee_id,
                event_type="PROFILE_DOC_REMINDER",
                title="Action Required: Complete Profile & Documents",
                message=f"Reminder from HR ({admin.username}): Please update your {', '.join(missing_parts)} in My Dashboard.",
                related_entity_type="EMPLOYEE",
                related_entity_id=emp.employee_id,
            )
            reminded_ids.append(emp.employee_id)

    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="INCOMPLETE_PROFILE_REMINDER_SENT",
            entity_type="NOTIFICATION",
            entity_id=str(len(reminded_ids)),
            after_values=json.dumps({"sent_count": len(reminded_ids), "employee_ids": reminded_ids}),
            reason="Sent profile and document completion reminders to incomplete employees",
        )
    )
    db.commit()
    return {
        "message": (
            f"Reminder notification sent to {len(reminded_ids)} employee(s) with incomplete profiles/documents."
            if reminded_ids
            else "All active employees have already completed their profile and required documents."
        ),
        "sent_count": len(reminded_ids),
        "employee_ids": reminded_ids,
    }


@router.post("/send")
def send_custom_or_broadcast_notification(
    payload: SendNotificationRequest,
    admin: User = Depends(require_permission("employee.write")),
    db: Session = Depends(get_db),
):
    """Send a custom notification to a single employee or broadcast the same notification to all active employees."""
    mode = payload.target_mode.strip().upper()
    title = payload.title.strip()
    message = payload.message.strip()
    if mode not in ("SINGLE", "ALL"):
        raise HTTPException(status_code=400, detail="target_mode must be SINGLE or ALL.")
    if not title or not message:
        raise HTTPException(status_code=400, detail="Both title and message are required.")

    target_ids: list[str] = []
    if mode == "SINGLE":
        if not payload.employee_id:
            raise HTTPException(status_code=400, detail="employee_id is required when target_mode is SINGLE.")
        emp = db.query(Employee).filter(Employee.employee_id == payload.employee_id).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Target employee not found.")
        create_notification(
            db=db,
            recipient_role="EMPLOYEE",
            recipient_id=emp.employee_id,
            event_type="CUSTOM_NOTIFICATION",
            title=title,
            message=message,
            related_entity_type="EMPLOYEE",
            related_entity_id=emp.employee_id,
        )
        target_ids = [emp.employee_id]
    else:
        active_emps = db.query(Employee).filter(Employee.account_status == "ACTIVE").order_by(Employee.employee_id.asc()).all()
        for emp in active_emps:
            create_notification(
                db=db,
                recipient_role="EMPLOYEE",
                recipient_id=emp.employee_id,
                event_type="BROADCAST_ANNOUNCEMENT",
                title=title,
                message=message,
                related_entity_type="BROADCAST",
                related_entity_id=emp.employee_id,
            )
            target_ids.append(emp.employee_id)

    db.add(
        AuditLog(
            actor=admin.username,
            actor_role=admin.role,
            action="BROADCAST_NOTIFICATION_SENT" if mode == "ALL" else "CUSTOM_NOTIFICATION_SENT",
            entity_type="NOTIFICATION",
            entity_id=target_ids[0] if len(target_ids) == 1 else f"ALL({len(target_ids)})",
            after_values=json.dumps({"target_mode": mode, "sent_count": len(target_ids), "title": title}),
            reason=f"HR/Admin sent {mode.lower()} notification",
        )
    )
    db.commit()
    return {
        "message": (
            f"Notification sent to {target_ids[0]}."
            if mode == "SINGLE"
            else f"Broadcast notification sent to all {len(target_ids)} active employee(s)."
        ),
        "target_mode": mode,
        "sent_count": len(target_ids),
        "employee_ids": target_ids,
    }
