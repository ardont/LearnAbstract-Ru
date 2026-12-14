"""Independent browser sessions for the teacher. Basic auth remains available for clients."""

import hmac
import os
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import delete

from services.core_service.db.database import get_db_session
from services.core_service.db.models import TeacherSession, utcnow

TEACHER_USER = os.getenv("TEACHER_USER", "teacher")
TEACHER_PASSWORD = os.getenv("TEACHER_PASSWORD") or secrets.token_urlsafe(32)
security = HTTPBasic(auto_error=False)
COOKIE = "learn_teacher"


def valid_teacher(login, password):
    return secrets.compare_digest(login.encode(), TEACHER_USER.encode()) and secrets.compare_digest(
        password.encode(), TEACHER_PASSWORD.encode()
    )


def signature(token):
    return hmac.new(TEACHER_PASSWORD.encode(), (TEACHER_USER + ":" + token).encode(), "sha256").hexdigest()


async def end_session(request, response):
    old = request.cookies.get(COOKIE)
    if old:
        async with get_db_session() as db:
            await db.execute(delete(TeacherSession).where(TeacherSession.token_hash == signature(old)))


async def start_session(request: Request, response: Response):
    await end_session(request, response)
    token = secrets.token_urlsafe(32)
    async with get_db_session() as db:
        await db.execute(delete(TeacherSession).where(TeacherSession.expires <= utcnow()))
        db.add(TeacherSession(token_hash=signature(token), expires=utcnow() + timedelta(hours=8)))
    response.set_cookie(COOKIE, token, httponly=True, secure=request.url.scheme == "https",
                        samesite="strict", max_age=8 * 3600)


async def check_basic_auth(
    request: Request, credentials: HTTPBasicCredentials | None = Depends(security)
) -> str:
    if token := request.cookies.get(COOKIE):
        async with get_db_session() as db:
            session = await db.get(TeacherSession, signature(token))
            if session and session.expires > utcnow():
                return TEACHER_USER
    # Older browsers can keep sending cached Basic credentials after a UI logout.
    if credentials and not request.cookies.get("teacher_signed_out"):
        if valid_teacher(credentials.username, credentials.password):
            return TEACHER_USER
    headers = {} if request.headers.get("x-portal") else {"WWW-Authenticate": "Basic"}
    raise HTTPException(401, "Войди в кабинет учителя.", headers=headers)
