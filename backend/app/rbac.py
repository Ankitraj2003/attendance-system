"""Centralized Role-Based Access Control (RBAC) catalog and FastAPI dependencies.

Supports the five canonical HRMS roles (default-deny):
- SUPER_ADMIN: System ownership, security, user/role management, forced password resets, all HR modules
- HR_ADMIN: HR operations, employees, attendance/leave, letters, onboarding, exit (no Super Admin security config)
- MANAGER: Assigned team/department attendance, leave approvals, team calendar & reports
- EMPLOYEE: Personal self-service only (own profile, attendance, leave, documents, letters, assets)
- AUDITOR: Read-only governance, reports, and audit history
"""
from typing import Callable, Dict, Iterable, List, Set

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Permission, Role, RolePermission, User, UserRoleAssignment

CANONICAL_ROLES: Dict[str, str] = {
    "SUPER_ADMIN": "System ownership, security, user/role administration, and full HRMS access",
    "HR_ADMIN": "HR operations, employee master, attendance/leave, documents, recruitment, and exit",
    "MANAGER": "Assigned team oversight, team attendance, and leave approvals",
    "EMPLOYEE": "Personal self-service dashboard for own records only",
    "AUDITOR": "Read-only governance, reporting, and audit log review",
}

PERMISSION_CATALOG: Dict[str, str] = {
    "employee.read.self": "View own employee profile and attendance",
    "employee.update.self": "Update permitted self-service profile fields",
    "employee.read.team": "View assigned team employees",
    "employee.read.all": "View all employees",
    "employee.write": "Create and update employee records",
    "attendance.read.self": "View own attendance records",
    "attendance.read.team": "View assigned team attendance",
    "attendance.read.all": "View all attendance records",
    "attendance.correct": "Add or correct attendance records",
    "leave.submit.self": "Submit own leave requests",
    "leave.approve": "Approve or reject leave requests",
    "document.read.self": "View and download own documents and letters",
    "document.template.manage": "Upload and activate official letterhead templates",
    "document.issue": "Generate, approve, and issue employee/intern letters",
    "export.create": "Export attendance and HR reports",
    "user.read": "List user accounts and roles",
    "user.manage": "Create, activate, deactivate user accounts",
    "user.provision": "Provision verified employee email login accounts",
    "user.reset_password": "Initiate forced password resets and session revocation",
    "role.grant": "Assign or modify user roles",
    "audit.read": "Read security and operational audit logs",
}

ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "SUPER_ADMIN": set(PERMISSION_CATALOG.keys()),
    "HR_ADMIN": {
        "employee.read.self",
        "employee.update.self",
        "employee.read.all",
        "employee.write",
        "attendance.read.self",
        "attendance.read.all",
        "attendance.correct",
        "leave.submit.self",
        "leave.approve",
        "document.read.self",
        "document.template.manage",
        "document.issue",
        "export.create",
        "user.read",
        "user.provision",
        "audit.read",
    },
    "MANAGER": {
        "employee.read.self",
        "employee.update.self",
        "employee.read.team",
        "attendance.read.self",
        "attendance.read.team",
        "leave.submit.self",
        "leave.approve",
        "document.read.self",
    },
    "EMPLOYEE": {
        "employee.read.self",
        "employee.update.self",
        "attendance.read.self",
        "leave.submit.self",
        "document.read.self",
    },
    "AUDITOR": {
        "employee.read.all",
        "attendance.read.all",
        "export.create",
        "user.read",
        "audit.read",
    },
}


def normalize_role(role_name: str) -> str:
    """Normalize role name; legacy ADMIN maps to SUPER_ADMIN during transition."""
    raw = (role_name or "").strip().upper()
    if raw == "ADMIN":
        return "SUPER_ADMIN"
    return raw


def get_user_permissions(user: User, db: Session | None = None) -> List[str]:
    """Resolve effective permission codes for a user (default-deny for unknown roles)."""
    norm_role = normalize_role(user.role)
    perms: Set[str] = set(ROLE_PERMISSIONS.get(norm_role, set()))

    if db is not None:
        # Also include any explicit database role assignments if present
        rows = (
            db.query(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(UserRoleAssignment, UserRoleAssignment.role_id == RolePermission.role_id)
            .filter(UserRoleAssignment.user_id == user.id)
            .all()
        )
        for (code,) in rows:
            perms.add(code)

    return sorted(perms)


def require_permission(permission_code: str) -> Callable:
    """FastAPI dependency enforcing a specific backend permission (default-deny)."""
    def _checker(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        perms = get_user_permissions(current_user, db)
        if permission_code not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: missing required permission '{permission_code}'.",
            )
        return current_user

    return _checker


def require_any_permission(*permission_codes: str) -> Callable:
    """FastAPI dependency allowing access if the user holds at least one listed permission."""
    required = set(permission_codes)

    def _checker(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:
        perms = set(get_user_permissions(current_user, db))
        if not (perms & required):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: insufficient permissions.",
            )
        return current_user

    return _checker


def require_roles(allowed_roles: Iterable[str]) -> Callable:
    """FastAPI dependency enforcing membership in one of the allowed canonical roles."""
    allowed_set = {normalize_role(r) for r in allowed_roles}

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if normalize_role(current_user.role) not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access restricted: insufficient role privileges.",
            )
        return current_user

    return _checker


def ensure_rbac_catalog_seeded(db: Session) -> None:
    """Idempotently ensure the 5 canonical roles, permissions, and mappings exist in DB."""
    role_map: Dict[str, Role] = {}
    for name, desc in CANONICAL_ROLES.items():
        role = db.query(Role).filter(Role.name == name).first()
        if not role:
            role = Role(name=name, description=desc)
            db.add(role)
            db.flush()
        role_map[name] = role

    perm_map: Dict[str, Permission] = {}
    for code, desc in PERMISSION_CATALOG.items():
        perm = db.query(Permission).filter(Permission.code == code).first()
        if not perm:
            perm = Permission(code=code, description=desc)
            db.add(perm)
            db.flush()
        perm_map[code] = perm

    for role_name, perm_codes in ROLE_PERMISSIONS.items():
        role_id = role_map[role_name].id
        existing_perm_ids = {
            rp.permission_id
            for rp in db.query(RolePermission).filter(RolePermission.role_id == role_id).all()
        }
        for code in perm_codes:
            pid = perm_map[code].id
            if pid not in existing_perm_ids:
                db.add(RolePermission(role_id=role_id, permission_id=pid))
    db.commit()
