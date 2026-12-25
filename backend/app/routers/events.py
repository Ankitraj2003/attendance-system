import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_current_user, hash_token
from app.database import get_db
from app.models import Employee, User, UserSession
from app.routers.auth import REFRESH_COOKIE_NAME, SSE_COOKIE_NAME
from app.services.event_service import broadcaster


router = APIRouter(prefix="/api/events", tags=["Real-time Events"])


def _authenticate_sse_request(request: Request, db: Session) -> User:
    """Authenticate SSE clients via Bearer JWT, scoped SSE cookie, or active refresh cookie."""
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return get_current_user(token=token, db=db)

    sse_cookie = request.cookies.get(SSE_COOKIE_NAME)
    if sse_cookie:
        return get_current_user(token=sse_cookie, db=db)

    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        sess = (
            db.query(UserSession)
            .filter(
                UserSession.refresh_token_hash == hash_token(raw_refresh),
                UserSession.revoked_at.is_(None),
            )
            .first()
        )
        if sess:
            now = datetime.now(timezone.utc)
            exp = sess.expires_at
            if exp and exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if not exp or now < exp:
                user = db.query(User).filter(User.id == sess.user_id, User.account_status == "ACTIVE").first()
                if user:
                    return user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required to connect to real-time events.",
    )


@router.get("/stream")
async def event_stream(request: Request, db: Session = Depends(get_db)):
    current_user = _authenticate_sse_request(request, db)
    linked_emp = db.query(Employee).filter(Employee.user_id == current_user.id).first()
    queue = await broadcaster.subscribe(
        role=current_user.role,
        employee_id=linked_emp.employee_id if linked_emp else None,
    )

    async def event_generator():
        try:
            yield 'data: {"event": "CONNECTED", "message": "SSE stream initialized"}\n\n'
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield 'data: {"event": "PING"}\n\n'
        except asyncio.CancelledError:
            pass
        finally:
            broadcaster.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
