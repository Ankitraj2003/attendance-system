"""Atomic PostgreSQL-backed login throttling and lockout service.

Enforces the required policy:
- 5 consecutive failed password attempts per normalized login ID -> 180-second lockout.
- Separate higher IP threshold (25 attempts / 15-min window) to avoid locking out an office NAT.
- Requests during lockout do NOT extend locked_until.
- Authoritative state lives in `auth_throttle_state` (shared across all API instances).
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.auth import hash_token
from app.database import SessionLocal
from app.models import AuthThrottleState

logger = logging.getLogger("rate_limiter")

MAX_ATTEMPTS = 5
MAX_IP_ATTEMPTS = 25
LOCKOUT_DURATION_SECONDS = 180  # Exact 3-minute lockout after 5th failure
ATTEMPT_WINDOW_SECONDS = 900    # 15-minute observation window


def _utc_now(now: Optional[datetime] = None) -> datetime:
    dt = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _subject_keys(client_ip: str, username: str):
    clean_user = (username or "").strip().lower()
    clean_ip = (client_ip or "unknown").strip().lower()
    return (
        hash_token(f"acct:{clean_user}"),
        hash_token(f"ip:{clean_ip}"),
    )


def _get_session(db: Optional[Session]):
    if db is not None:
        return db, False
    return SessionLocal(), True


def check_login_rate_limit(
    client_ip: str,
    username: str,
    db: Optional[Session] = None,
    now: Optional[datetime] = None,
) -> None:
    """Block login if account or IP is currently within an active 180s lockout."""
    current = _utc_now(now)
    acct_key, ip_key = _subject_keys(client_ip, username)
    session, owned = _get_session(db)
    try:
        rows = (
            session.query(AuthThrottleState)
            .filter(AuthThrottleState.subject_key_hash.in_([acct_key, ip_key]))
            .all()
        )
        for row in rows:
            locked_until = _as_utc(row.locked_until)
            if locked_until and current < locked_until:
                remaining_secs = max(1, int((locked_until - current).total_seconds()))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many failed login attempts. Login temporarily locked for {remaining_secs} second(s).",
                    headers={"Retry-After": str(remaining_secs)},
                )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Authoritative login throttle check failed: %s", exc)
        # Fail closed rather than silently disabling rate limiting
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable. Please try again shortly.",
        )
    finally:
        if owned:
            session.close()


def _increment_subject(session: Session, key_hash: str, threshold: int, current: datetime) -> None:
    row = (
        session.query(AuthThrottleState)
        .filter(AuthThrottleState.subject_key_hash == key_hash)
        .with_for_update()
        .first()
    )
    if row is None:
        row = AuthThrottleState(
            subject_key_hash=key_hash,
            failed_count=1,
            window_started_at=current,
            locked_until=None,
            updated_at=current,
        )
        session.add(row)
        return

    locked_until = _as_utc(row.locked_until)
    # Never extend an active lockout on repeated attempts
    if locked_until and current < locked_until:
        return

    window_start = _as_utc(row.window_started_at) or current
    # Reset counter if lockout expired or observation window elapsed
    if (locked_until and current >= locked_until) or (
        (current - window_start).total_seconds() > ATTEMPT_WINDOW_SECONDS
    ):
        row.failed_count = 1
        row.window_started_at = current
        row.locked_until = None
        row.updated_at = current
        return

    row.failed_count += 1
    row.updated_at = current
    if row.failed_count >= threshold:
        row.locked_until = current + timedelta(seconds=LOCKOUT_DURATION_SECONDS)


def record_login_failure(
    client_ip: str,
    username: str,
    db: Optional[Session] = None,
    now: Optional[datetime] = None,
) -> None:
    """Atomically increment failure counters; 5th failure sets exact 180s lockout."""
    current = _utc_now(now)
    acct_key, ip_key = _subject_keys(client_ip, username)
    session, owned = _get_session(db)
    try:
        _increment_subject(session, acct_key, MAX_ATTEMPTS, current)
        _increment_subject(session, ip_key, MAX_IP_ATTEMPTS, current)
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.error("Failed to record login failure: %s", exc)
    finally:
        if owned:
            session.close()


def record_login_success(
    client_ip: str,
    username: str,
    db: Optional[Session] = None,
) -> None:
    """Clear the authenticated account's consecutive failure state on successful login."""
    acct_key, _ = _subject_keys(client_ip, username)
    session, owned = _get_session(db)
    try:
        session.query(AuthThrottleState).filter(
            AuthThrottleState.subject_key_hash == acct_key
        ).delete(synchronize_session=False)
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.warning("Failed to clear login throttle on success: %s", exc)
    finally:
        if owned:
            session.close()


def reset_all_rate_limits(db: Optional[Session] = None) -> None:
    """Testing utility to clear all throttle rows."""
    session, owned = _get_session(db)
    try:
        session.query(AuthThrottleState).delete(synchronize_session=False)
        session.commit()
    except Exception:
        session.rollback()
    finally:
        if owned:
            session.close()
