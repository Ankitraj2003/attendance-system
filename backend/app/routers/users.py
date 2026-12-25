"""User Management, 5-Role RBAC Administration, and Safe Employee Account Provisioning."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import (
    generate_secure_token,
    get_password_hash,
    hash_token,
    validate_password_policy,
)
from app.config import settings
from app.database import get_db
from app.models import AuditLog, Employee, PasswordResetToken, User, UserSession
from app.rbac import (
    CANONICAL_ROLES,
    ROLE_PERMISSIONS,
    normalize_role,
    require_permission,
)
from app.routers.auth import get_client_ip
from app.schemas import UserCreateRequest, UserDirectoryItem, UserRoleUpdateRequest

router = APIRouter(prefix="/api/users", tags=["Users & RBAC"])


def _revoke_sessions(db: Session, user_id: int, now: datetime) -> None:
    db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)


@router.get("/roles")
def list_roles_catalog(
    current_user: User = Depends(require_permission("user.read")),
):
    return [
        {
            "name": role_name,
            "description": desc,
            "permissions": sorted(ROLE_PERMISSIONS.get(role_name, set())),
        }
        for role_name, desc in CANONICAL_ROLES.items()
    ]


@router.get("", response_model=List[UserDirectoryItem])
def list_users(
    role: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    current_user: User = Depends(require_permission("user.read")),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.id.asc()).all()
    items: List[Dict[str, Any]] = []

    role_filter = normalize_role(role) if role and role != "ALL" else None
    stat_filter = status_filter.upper() if status_filter and status_filter != "ALL" else None
    q = (search or "").strip().lower()

    for u in users:
        canon = normalize_role(u.role)
        if role_filter and canon != role_filter:
            continue
        if stat_filter and u.account_status != stat_filter:
            continue
        emp = u.employee
        if q:
            haystack = " ".join(
                filter(
                    None,
                    [
                        u.username,
                        u.email,
                        emp.employee_id if emp else "",
                        emp.name if emp else "",
                        emp.department if emp else "",
                    ],
                )
            ).lower()
            if q not in haystack:
                continue

        items.append(
            {
                "id": u.id,
                "username": u.username,
                "email": u.email,
                "role": u.role,
                "canonical_role": canon,
                "account_status": u.account_status,
                "must_change_password": bool(u.must_change_password),
                "mfa_enabled": bool(u.mfa_enabled),
                "last_login_at": u.last_login_at,
                "created_at": u.created_at,
                "linked_employee_id": emp.employee_id if emp else None,
                "linked_employee_name": emp.name if emp else None,
                "linked_department": emp.department if emp else None,
            }
        )

    return items


@router.post("", status_code=status.HTTP_201_CREATED)
def create_user_account(
    payload: UserCreateRequest,
    request: Request,
    super_admin: User = Depends(require_permission("user.manage")),
    db: Session = Depends(get_db),
):
    target_role = (payload.role or "").strip().upper()
    if target_role not in CANONICAL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role. Allowed roles: {', '.join(CANONICAL_ROLES.keys())}.",
        )

    norm_email = str(payload.email).strip().lower()
    username = (payload.username or norm_email).strip().lower()

    existing = (
        db.query(User)
        .filter((func.lower(User.email) == norm_email) | (func.lower(User.username) == username))
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user account with this email or username already exists.",
        )

    now = datetime.now(timezone.utc)
    dev_activation_token = None
    if payload.password:
        validate_password_policy(payload.password)
        pwd_hash = get_password_hash(payload.password)
        must_change = False
    else:
        # Unusable random password until user activates via one-time token
        pwd_hash = get_password_hash(generate_secure_token(32))
        must_change = True

    user = User(
        username=username,
        email=norm_email,
        password_hash=pwd_hash,
        role=target_role,
        account_status="ACTIVE",
        token_version=1,
        must_change_password=must_change,
        email_verified_at=now,
    )
    db.add(user)
    db.flush()

    if must_change:
        raw_token = generate_secure_token(32)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                initiated_by_user_id=super_admin.id,
                expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES),
            )
        )
        if settings.RETURN_ONE_TIME_TOKEN_IN_UI:
            dev_activation_token = raw_token

    db.add(
        AuditLog(
            actor=super_admin.username,
            actor_role=super_admin.role,
            action="USER_CREATED",
            entity_type="USER",
            entity_id=str(user.id),
            reason=f"Created user account with role {target_role}",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()
    db.refresh(user)

    res = {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "account_status": user.account_status,
        "must_change_password": bool(user.must_change_password),
    }
    if dev_activation_token:
        res["dev_activation_token"] = dev_activation_token
    return res


@router.patch("/{user_id}/role")
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    request: Request,
    super_admin: User = Depends(require_permission("role.grant")),
    db: Session = Depends(get_db),
):
    new_role = (payload.role or "").strip().upper()
    if new_role not in CANONICAL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role. Allowed roles: {', '.join(CANONICAL_ROLES.keys())}.",
        )

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found")
    if target.id == super_admin.id and new_role != "SUPER_ADMIN":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove your own SUPER_ADMIN role.",
        )

    old_role = target.role
    now = datetime.now(timezone.utc)
    target.role = new_role
    target.token_version = (target.token_version or 1) + 1
    _revoke_sessions(db, target.id, now)

    db.add(
        AuditLog(
            actor=super_admin.username,
            actor_role=super_admin.role,
            action="USER_ROLE_CHANGED",
            entity_type="USER",
            entity_id=str(target.id),
            before_values=f'{{"role": "{old_role}"}}',
            after_values=f'{{"role": "{new_role}"}}',
            reason=f"Role updated from {old_role} to {new_role}; sessions revoked",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()
    return {"message": f"Role updated to {new_role}.", "user_id": target.id, "role": target.role}


@router.post("/{user_id}/toggle-status")
def toggle_user_status(
    user_id: int,
    request: Request,
    super_admin: User = Depends(require_permission("user.manage")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found")
    if target.id == super_admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own active administrator account.",
        )

    old_status = target.account_status
    new_status = "INACTIVE" if old_status == "ACTIVE" else "ACTIVE"
    now = datetime.now(timezone.utc)
    target.account_status = new_status
    target.token_version = (target.token_version or 1) + 1
    _revoke_sessions(db, target.id, now)

    db.add(
        AuditLog(
            actor=super_admin.username,
            actor_role=super_admin.role,
            action="USER_STATUS_CHANGED",
            entity_type="USER",
            entity_id=str(target.id),
            before_values=f'{{"account_status": "{old_status}"}}',
            after_values=f'{{"account_status": "{new_status}"}}',
            reason=f"User status toggled to {new_status}; active sessions revoked",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()
    return {"message": f"User status updated to {new_status}.", "user_id": target.id, "account_status": new_status}


@router.get("/provisioning/dry-run")
def employee_provisioning_dry_run(
    current_user: User = Depends(require_permission("user.provision")),
    db: Session = Depends(get_db),
):
    """Read-only account-mapping dry run (Implementation Plan Section 13.3)."""
    employees = db.query(Employee).order_by(Employee.employee_id.asc()).all()
    existing_user_emails = {
        (u.email or "").strip().lower() for u in db.query(User.email).all()
    }

    email_counts: Dict[str, int] = {}
    for emp in employees:
        norm = (emp.work_email or "").strip().lower()
        if norm:
            email_counts[norm] = email_counts.get(norm, 0) + 1

    eligible = []
    already_linked = []
    inactive = []
    exceptions = []

    for emp in employees:
        norm_email = (emp.work_email or "").strip().lower()
        row = {
            "employee_id": emp.employee_id,
            "name": emp.name,
            "department": emp.department,
            "work_email": norm_email,
            "account_status": emp.account_status,
            "user_id": emp.user_id,
        }
        if emp.user_id is not None:
            already_linked.append(row)
        elif emp.account_status != "ACTIVE":
            inactive.append(row)
        elif not norm_email or "@" not in norm_email:
            exceptions.append({**row, "reason": "Missing or invalid work_email"})
        elif email_counts.get(norm_email, 0) > 1:
            exceptions.append({**row, "reason": "Duplicate work_email across employees"})
        elif norm_email in existing_user_emails:
            exceptions.append({**row, "reason": "Email already belongs to an existing user account"})
        else:
            eligible.append(row)

    return {
        "summary": {
            "total_employees": len(employees),
            "eligible_for_provisioning": len(eligible),
            "already_linked": len(already_linked),
            "inactive_skipped": len(inactive),
            "exceptions": len(exceptions),
        },
        "eligible": eligible,
        "already_linked": already_linked,
        "inactive": inactive,
        "exceptions": exceptions,
    }


@router.post("/provision-employee/{employee_id}", status_code=status.HTTP_201_CREATED)
def provision_employee_account(
    employee_id: str,
    request: Request,
    actor: User = Depends(require_permission("user.provision")),
    db: Session = Depends(get_db),
):
    """Safely create an EMPLOYEE login account using verified work_email and link employees.user_id."""
    emp = db.query(Employee).filter(Employee.employee_id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if emp.account_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot provision a login account for an inactive employee.",
        )
    if emp.user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Employee is already linked to a user account.",
        )

    norm_email = (emp.work_email or "").strip().lower()
    if not norm_email or "@" not in norm_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Employee does not have a valid work email address.",
        )

    existing_user = (
        db.query(User)
        .filter((func.lower(User.email) == norm_email) | (func.lower(User.username) == norm_email))
        .first()
    )
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user account with this work email already exists. Resolve conflict before linking.",
        )

    now = datetime.now(timezone.utc)
    raw_activation_token = generate_secure_token(32)
    expires_at = now + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)

    user = User(
        username=norm_email,
        email=norm_email,
        password_hash=get_password_hash(generate_secure_token(32)),
        role="EMPLOYEE",
        account_status="ACTIVE",
        token_version=1,
        must_change_password=True,
        email_verified_at=now,
    )
    db.add(user)
    db.flush()

    emp.user_id = user.id
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_activation_token),
            initiated_by_user_id=actor.id,
            expires_at=expires_at,
        )
    )
    db.add(
        AuditLog(
            actor=actor.username,
            actor_role=actor.role,
            action="EMPLOYEE_ACCOUNT_PROVISIONED",
            entity_type="EMPLOYEE",
            entity_id=emp.employee_id,
            after_values=f'{{"user_id": {user.id}, "role": "EMPLOYEE"}}',
            reason=f"Provisioned email login account for {emp.employee_id}",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()

    result = {
        "message": f"Account provisioned for {emp.name} ({emp.employee_id}).",
        "employee_id": emp.employee_id,
        "user_id": user.id,
        "login_email": norm_email,
        "expires_at": expires_at.isoformat(),
    }
    if settings.RETURN_ONE_TIME_TOKEN_IN_UI:
        result["dev_activation_token"] = raw_activation_token
    return result
