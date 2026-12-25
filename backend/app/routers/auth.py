import ipaddress
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import (
    create_access_token,
    generate_secure_token,
    get_current_super_admin,
    get_current_user,
    get_password_hash,
    hash_token,
    needs_password_rehash,
    validate_password_policy,
    verify_password,
)
from app.config import settings
from app.database import get_db
from app.models import AuditLog, PasswordResetToken, User, UserSession
from app.rate_limiter import (
    check_login_rate_limit,
    record_login_failure,
    record_login_success,
)
from app.schemas import (
    ChangePasswordRequest,
    ResetPasswordRequest,
    SessionInfoResponse,
    SetInitialPasswordRequest,
    Token,
    UserResponse,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "expandit_refresh_token"
SSE_COOKIE_NAME = "expandit_sse_token"


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_trusted_proxy(socket_host: Optional[str]) -> bool:
    if not settings.TRUSTED_PROXY_IPS:
        return False
    allowed = [p.strip() for p in settings.TRUSTED_PROXY_IPS.split(",") if p.strip()]
    if "*" in allowed:
        return True
    return bool(socket_host and socket_host in allowed)


def get_client_ip(request: Request) -> str:
    """Extract client IP; trust forwarded headers only when arriving from configured trusted proxies."""
    socket_host = request.client.host if request.client and request.client.host else None
    if _is_trusted_proxy(socket_host):
        for header in ("CF-Connecting-IP", "True-Client-IP", "X-Real-IP"):
            ip = request.headers.get(header)
            if ip:
                clean = ip.strip()
                try:
                    ipaddress.ip_address(clean)
                    return clean
                except ValueError:
                    pass

        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            for part in (p.strip() for p in forwarded.split(",") if p.strip()):
                try:
                    ipaddress.ip_address(part)
                    return part
                except ValueError:
                    continue

    return socket_host or "unknown"


def _cookie_secure() -> bool:
    return settings.ENVIRONMENT == "production" or settings.COOKIE_SAMESITE == "none"


def _set_refresh_cookie(response: Response, raw_refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        httponly=True,
        secure=_cookie_secure(),
        samesite=settings.COOKIE_SAMESITE,
        path="/api/auth",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _set_sse_cookie(response: Response, username: str, role: str, token_version: int) -> None:
    sse_jwt = create_access_token(
        data={"sub": username, "role": role, "token_version": token_version, "purpose": "sse"}
    )
    response.set_cookie(
        key=SSE_COOKIE_NAME,
        value=sse_jwt,
        httponly=True,
        secure=_cookie_secure(),
        samesite=settings.COOKIE_SAMESITE,
        path="/api/events",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/auth",
        httponly=True,
        secure=_cookie_secure(),
        samesite=settings.COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=SSE_COOKIE_NAME,
        path="/api/events",
        httponly=True,
        secure=_cookie_secure(),
        samesite=settings.COOKIE_SAMESITE,
    )


def _revoke_all_user_sessions(db: Session, user_id: int, now: datetime) -> None:
    db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)


@router.post("/login", response_model=Token)
def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    client_ip = get_client_ip(request)
    raw_identifier = (form_data.username or "").strip()
    norm_identifier = raw_identifier.lower()

    # 1. Enforce authoritative 5-attempt / 180-second lockout
    check_login_rate_limit(client_ip, norm_identifier, db=db)

    user = (
        db.query(User)
        .filter(
            (User.username == raw_identifier)
            | (func.lower(User.email) == norm_identifier)
        )
        .first()
    )

    now = datetime.now(timezone.utc)
    used_one_time_token = False
    password_ok = False

    if user and user.account_status == "ACTIVE":
        if verify_password(form_data.password, user.password_hash):
            password_ok = True
        elif user.must_change_password and (user.role or "").strip().upper() not in ("SUPER_ADMIN", "ADMIN"):
            # Temporary pre-email flow: allow non-Super-Admin users to sign in once with their
            # unexpired one-time activation/reset token as their temporary password.
            ott_row = (
                db.query(PasswordResetToken)
                .filter(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.token_hash == hash_token(form_data.password or ""),
                    PasswordResetToken.used_at.is_(None),
                )
                .first()
            )
            if ott_row and (_as_utc(ott_row.expires_at) is None or now < _as_utc(ott_row.expires_at)):
                ott_row.used_at = now
                password_ok = True
                used_one_time_token = True

    if not user or not password_ok or user.account_status != "ACTIVE":
        record_login_failure(client_ip, norm_identifier, db=db)
        reason = (
            "Inactive account login attempt"
            if (user and user.account_status != "ACTIVE")
            else "Invalid credentials supplied"
        )
        db.add(
            AuditLog(
                actor=norm_identifier or "anonymous",
                actor_role="UNKNOWN",
                action="LOGIN_FAILED",
                entity_type="AUTH",
                entity_id=str(user.id) if user else (norm_identifier or "unknown"),
                reason=reason,
                ip_address=client_ip,
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username/email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Transparently upgrade legacy bcrypt hashes to Argon2id on successful regular password login
    if not used_one_time_token and needs_password_rehash(user.password_hash):
        user.password_hash = get_password_hash(form_data.password)
    user.last_login_at = now

    # Reset account failure state
    record_login_success(client_ip, norm_identifier, db=db)

    # Create server-side session with rotating refresh token
    session_id = uuid.uuid4().hex
    raw_refresh = generate_secure_token(48)
    user_session = UserSession(
        session_id=session_id,
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        ip_address=client_ip,
        user_agent=(request.headers.get("User-Agent") or "")[:255],
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        last_activity_at=now,
    )
    db.add(user_session)
    db.add(
        AuditLog(
            actor=user.username,
            actor_role=user.role,
            action="ONE_TIME_TOKEN_LOGIN" if used_one_time_token else "LOGIN_SUCCESS",
            entity_type="AUTH",
            entity_id=str(user.id),
            reason=(
                "First-time login using one-time token; password setup required"
                if used_one_time_token
                else "Successful authentication"
            ),
            ip_address=client_ip,
        )
    )
    db.commit()

    token_version = getattr(user, "token_version", 1) or 1
    _set_refresh_cookie(response, raw_refresh)
    _set_sse_cookie(response, user.username, user.role, token_version)

    token = create_access_token(
        data={
            "sub": user.username,
            "role": user.role,
            "token_version": token_version,
            "sid": session_id,
        }
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user.role,
        "username": user.username,
        "must_change_password": bool(user.must_change_password),
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/refresh", response_model=Token)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session missing. Please log in again.",
        )

    client_ip = get_client_ip(request)
    now = datetime.now(timezone.utc)
    token_digest = hash_token(raw_refresh)

    sess = (
        db.query(UserSession)
        .filter(UserSession.refresh_token_hash == token_digest)
        .first()
    )
    if not sess:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh session. Please log in again.",
        )

    user = db.query(User).filter(User.id == sess.user_id).first()
    if not user or user.account_status != "ACTIVE":
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is no longer active.",
        )

    # Replay detection: presenting a revoked refresh token revokes all sessions for the user
    if sess.revoked_at is not None:
        _revoke_all_user_sessions(db, user.id, now)
        user.token_version = (user.token_version or 1) + 1
        db.add(
            AuditLog(
                actor=user.username,
                actor_role=user.role,
                action="SESSION_REPLAY_DETECTED",
                entity_type="AUTH",
                entity_id=str(user.id),
                reason="Revoked refresh token replayed; all active sessions invalidated",
                ip_address=client_ip,
            )
        )
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked due to security check. Please log in again.",
        )

    expires_at = _as_utc(sess.expires_at)
    if expires_at and now >= expires_at:
        sess.revoked_at = now
        db.commit()
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please log in again.",
        )

    # Rotate refresh token hash
    new_raw_refresh = generate_secure_token(48)
    sess.refresh_token_hash = hash_token(new_raw_refresh)
    sess.last_activity_at = now
    sess.ip_address = client_ip
    db.commit()

    token_version = user.token_version or 1
    _set_refresh_cookie(response, new_raw_refresh)
    _set_sse_cookie(response, user.username, user.role, token_version)

    access_token = create_access_token(
        data={
            "sub": user.username,
            "role": user.role,
            "token_version": token_version,
            "sid": sess.session_id,
        }
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "role": user.role,
        "username": user.username,
        "must_change_password": bool(user.must_change_password),
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        sess = (
            db.query(UserSession)
            .filter(UserSession.refresh_token_hash == hash_token(raw_refresh))
            .first()
        )
        if sess and sess.revoked_at is None:
            sess.revoked_at = now
            user = db.query(User).filter(User.id == sess.user_id).first()
            if user:
                db.add(
                    AuditLog(
                        actor=user.username,
                        actor_role=user.role,
                        action="LOGOUT",
                        entity_type="AUTH",
                        entity_id=str(user.id),
                        reason="User logged out; refresh session revoked",
                        ip_address=get_client_ip(request),
                    )
                )
            db.commit()

    _clear_refresh_cookie(response)
    return {"message": "Logged out successfully."}


@router.get("/sessions", response_model=List[SessionInfoResponse])
def list_active_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    return (
        db.query(UserSession)
        .filter(
            UserSession.user_id == current_user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_activity_at.desc())
        .all()
    )


@router.post("/sessions/revoke-all")
def revoke_all_sessions(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    user = db.query(User).filter(User.id == current_user.id).first()
    if user:
        _revoke_all_user_sessions(db, user.id, now)
        user.token_version = (user.token_version or 1) + 1
        db.add(
            AuditLog(
                actor=user.username,
                actor_role=user.role,
                action="SESSIONS_REVOKED_ALL",
                entity_type="AUTH",
                entity_id=str(user.id),
                reason="User revoked all active sessions",
                ip_address=get_client_ip(request),
            )
        )
        db.commit()
    _clear_refresh_cookie(response)
    return {"message": "All active sessions have been revoked."}


@router.get("/me", response_model=UserResponse)
def read_current_user(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.rbac import get_user_permissions

    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "role": current_user.role,
        "account_status": current_user.account_status,
        "must_change_password": bool(current_user.must_change_password),
        "mfa_enabled": bool(current_user.mfa_enabled),
        "last_login_at": current_user.last_login_at,
        "email_verified_at": current_user.email_verified_at,
        "permissions": get_user_permissions(current_user, db),
        "linked_employee_id": current_user.employee.employee_id if current_user.employee else None,
    }


@router.post("/change-password")
def change_password(
    request: Request,
    response: Response,
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    client_ip = get_client_ip(request)

    if not verify_password(payload.old_password, current_user.password_hash):
        db.add(
            AuditLog(
                actor=current_user.username,
                actor_role=current_user.role,
                action="PASSWORD_CHANGE_FAILED",
                entity_type="USER",
                entity_id=str(current_user.id),
                reason="Incorrect current password provided",
                ip_address=client_ip,
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    validate_password_policy(payload.new_password)

    user = db.query(User).filter(User.id == current_user.id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found",
        )

    now = datetime.now(timezone.utc)
    user.password_hash = get_password_hash(payload.new_password)
    user.token_version = (getattr(user, "token_version", 1) or 1) + 1
    user.must_change_password = False
    user.password_changed_at = now
    _revoke_all_user_sessions(db, user.id, now)

    db.add(
        AuditLog(
            actor=user.username,
            actor_role=user.role,
            action="PASSWORD_CHANGED",
            entity_type="USER",
            entity_id=str(user.id),
            reason="Password changed by user; all active sessions revoked",
            ip_address=client_ip,
        )
    )
    db.commit()
    db.refresh(user)
    _clear_refresh_cookie(response)
    return {"message": "Password changed successfully. All active sessions have been invalidated."}


@router.post("/set-initial-password", response_model=Token)
def set_initial_password(
    request: Request,
    response: Response,
    payload: SetInitialPasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Complete mandatory first-time password creation after one-time token login (non-Super-Admin only)."""
    if (current_user.role or "").strip().upper() in ("SUPER_ADMIN", "ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin accounts use standard password change instead of first-time token setup.",
        )
    if not current_user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Initial password setup is not required for this account.",
        )
    if payload.new_password != payload.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password and confirm password do not match.",
        )

    validate_password_policy(payload.new_password)

    user = db.query(User).filter(User.id == current_user.id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found")

    now = datetime.now(timezone.utc)
    client_ip = get_client_ip(request)
    user.password_hash = get_password_hash(payload.new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.token_version = (user.token_version or 1) + 1
    _revoke_all_user_sessions(db, user.id, now)

    # Issue a fresh session so the user proceeds directly to their dashboard
    session_id = uuid.uuid4().hex
    raw_refresh = generate_secure_token(48)
    db.add(
        UserSession(
            session_id=session_id,
            user_id=user.id,
            refresh_token_hash=hash_token(raw_refresh),
            ip_address=client_ip,
            user_agent=(request.headers.get("User-Agent") or "")[:255],
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            last_activity_at=now,
        )
    )
    db.add(
        AuditLog(
            actor=user.username,
            actor_role=user.role,
            action="INITIAL_PASSWORD_SET",
            entity_type="USER",
            entity_id=str(user.id),
            reason="User created permanent password after one-time token login",
            ip_address=client_ip,
        )
    )
    db.commit()
    db.refresh(user)

    _set_refresh_cookie(response, raw_refresh)
    access_token = create_access_token(
        data={
            "sub": user.username,
            "role": user.role,
            "token_version": user.token_version,
            "sid": session_id,
        }
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "role": user.role,
        "username": user.username,
        "must_change_password": False,
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@router.post("/admin/users/{user_id}/initiate-reset")
def admin_initiate_password_reset(
    user_id: int,
    request: Request,
    super_admin: User = Depends(get_current_super_admin),
    db: Session = Depends(get_db),
):
    """Super Admin initiates a one-time hashed reset token and revokes all active sessions."""
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)
    raw_token = generate_secure_token(32)

    # Invalidate any prior unused reset tokens for this user
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == target_user.id,
        PasswordResetToken.used_at.is_(None),
    ).update({PasswordResetToken.used_at: now}, synchronize_session=False)

    db.add(
        PasswordResetToken(
            user_id=target_user.id,
            token_hash=hash_token(raw_token),
            initiated_by_user_id=super_admin.id,
            expires_at=expires_at,
        )
    )

    target_user.must_change_password = True
    target_user.token_version = (target_user.token_version or 1) + 1
    _revoke_all_user_sessions(db, target_user.id, now)

    db.add(
        AuditLog(
            actor=super_admin.username,
            actor_role=super_admin.role,
            action="ADMIN_PASSWORD_RESET_INITIATED",
            entity_type="USER",
            entity_id=str(target_user.id),
            reason=f"Super Admin initiated password reset for user_id={target_user.id}; active sessions revoked",
            ip_address=get_client_ip(request),
        )
    )
    db.commit()

    result = {
        "message": "Password reset initiated and all active sessions revoked.",
        "user_id": target_user.id,
        "expires_at": expires_at.isoformat(),
    }
    # Return the one-time token once to the authorized Super Admin while SMTP email delivery is not configured
    if settings.RETURN_ONE_TIME_TOKEN_IN_UI:
        result["dev_reset_token"] = raw_token
    return result


@router.post("/reset-password")
def complete_password_reset(
    request: Request,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
):
    """Consume a single-use, unexpired reset token and set a new Argon2id password."""
    client_ip = get_client_ip(request)
    check_login_rate_limit(client_ip, "password_reset", db=db)

    now = datetime.now(timezone.utc)
    token_row = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == hash_token(payload.token or ""))
        .first()
    )
    if not token_row or token_row.used_at is not None or (
        _as_utc(token_row.expires_at) is not None and now >= _as_utc(token_row.expires_at)
    ):
        record_login_failure(client_ip, "password_reset", db=db)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    validate_password_policy(payload.new_password)

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if not user or user.account_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    user.password_hash = get_password_hash(payload.new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.token_version = (user.token_version or 1) + 1
    token_row.used_at = now
    _revoke_all_user_sessions(db, user.id, now)

    db.add(
        AuditLog(
            actor=user.username,
            actor_role=user.role,
            action="PASSWORD_RESET_COMPLETED",
            entity_type="USER",
            entity_id=str(user.id),
            reason="User completed password reset via one-time token",
            ip_address=client_ip,
        )
    )
    db.commit()
    return {"message": "Password has been reset successfully. Please sign in with your new password."}
