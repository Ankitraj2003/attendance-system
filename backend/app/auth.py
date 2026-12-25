import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError, VerificationError
from jose import JWTError, jwt
import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User, Employee, UserSession

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

# OWASP Argon2id baseline: 19 MiB memory, 2 iterations, 1 thread
_argon2_hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)

MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 128

_COMMON_PASSWORD_BLOCKLIST = {
    "password1234567",
    "password12345678",
    "123456789012345",
    "1234567890123456",
    "qwertyuiopasdfg",
    "admin1234567890",
    "expandit1234567",
    "expandit@123456",
    "welcome12345678",
    "letmein12345678",
    "changeme1234567",
}


def hash_token(raw_value: str) -> str:
    """Compute keyed HMAC-SHA256 digest for refresh/reset tokens and throttle keys."""
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        raw_value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_secure_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def validate_password_policy(password: str) -> None:
    """Enforce NIST SP 800-63B-4 length-and-blocklist password policy (no 72-byte truncation)."""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.",
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must not exceed {MAX_PASSWORD_LENGTH} characters.",
        )
    normalized = password.strip().lower()
    if normalized in _COMMON_PASSWORD_BLOCKLIST or len(set(normalized)) <= 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This password is too common or predictable. Please choose a stronger passphrase.",
        )


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not plain_password or not hashed_password:
        return False
    if hashed_password.startswith("$argon2"):
        try:
            return _argon2_hasher.verify(hashed_password, plain_password)
        except (VerifyMismatchError, InvalidHashError, VerificationError):
            return False
    # Legacy bcrypt verification (transparently rehashed to Argon2id on login)
    if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            return bcrypt.checkpw(plain_password.encode("utf-8")[:72], hashed_password.encode("utf-8"))
        except Exception:
            return False
    return False


def needs_password_rehash(hashed_password: str) -> bool:
    if not hashed_password or not hashed_password.startswith("$argon2"):
        return True
    try:
        return _argon2_hasher.check_needs_rehash(hashed_password)
    except Exception:
        return True


def get_password_hash(password: str) -> str:
    return _argon2_hasher.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def validate_token_and_user(token: Optional[str], db: Session) -> User:
    """Strictly validate JWT signature, sub claim, positive integer token_version, session, and active status."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is missing. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: Optional[str] = payload.get("sub")
        if username is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token claims. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid token signature. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account associated with this token does not exist.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.account_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account has been deactivated. Please contact an administrator.",
        )

    raw_token_version = payload.get("token_version")
    if raw_token_version is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing token version. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if isinstance(raw_token_version, bool) or not isinstance(raw_token_version, int) or raw_token_version <= 0:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing token version. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expected_version = getattr(user, "token_version", 1) or 1
    if raw_token_version != expected_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired or credentials have been changed. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # If JWT is bound to a server-side session, ensure it has not been revoked
    sid = payload.get("sid")
    if sid:
        sess = db.query(UserSession).filter(
            UserSession.session_id == sid,
            UserSession.user_id == user.id,
        ).first()
        if not sess or sess.revoked_at is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been revoked. Please log in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return user


def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    return validate_token_and_user(token, db)


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in ("ADMIN", "SUPER_ADMIN", "HR_ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted: Administrator authorization required.",
        )
    return current_user


def get_current_super_admin(current_user: User = Depends(get_current_user)) -> User:
    # Legacy ADMIN accounts retain access until explicitly mapped in Phase 3
    if current_user.role not in ("SUPER_ADMIN", "ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted: Super Administrator authorization required.",
        )
    return current_user


def get_current_admin_flexible(
    bearer_token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Validate admin authorization strictly via standard Authorization: Bearer header."""
    user = validate_token_and_user(bearer_token, db)
    if user.role not in ("ADMIN", "SUPER_ADMIN", "HR_ADMIN"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted: Administrator authorization required.",
        )
    return user


def get_employee_by_token(token: str, db: Session) -> Employee:
    if not settings.LEGACY_PORTAL_TOKEN_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Legacy employee portal links have been retired. Please sign in with your verified work email.",
        )
    employee = db.query(Employee).filter(Employee.token_secret == token).first()
    if not employee:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid employee attendance link.",
        )
    if employee.account_status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This employee account is inactive. Please contact HR.",
        )
    return employee
