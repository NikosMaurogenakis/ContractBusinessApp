from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from jose import jwt, JWTError, ExpiredSignatureError
from slowapi import Limiter
from slowapi.util import get_remote_address
import os
import unicodedata
from app.core.config import settings
from app.db.database import get_db
from app.db import models

SESSION_ABSOLUTE_CAP_DAYS = 60

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
DUMMY_PASSWORD_HASH = pwd_context.hash("FastSignDummyLoginPassword!2026")
# A process-local counter becomes a separate limit on every API replica.
# Redis keeps the same limit across FastAPI instances. Do not silently fall
# back to in-memory counters if Redis is unavailable: fail closed instead.
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=(
        os.getenv("RATE_LIMIT_REDIS_URL")
        or os.getenv("REDIS_URL", "redis://redis:6379/0")
    ),
    key_prefix="fastsign:http:",
    in_memory_fallback_enabled=False,
)

def normalize_email(
    email: str
) -> str:
    return (
        str(email)
        .strip()
        .lower()
    )

def validate_new_password(
    password: str
):
    if len(password) < 8:
        raise HTTPException(
            status_code=400,
            detail=(
                "Password must be at least "
                "8 characters long"
            )
        )

    if len(
        password.encode("utf-8")
    ) > 72:
        raise HTTPException(
            status_code=400,
            detail=(
                "Password is too long. "
                "Maximum encoded length is "
                "72 bytes."
            )
        )

    if not any(
        char.isupper()
        for char in password
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Password must contain at least "
                "one uppercase letter"
            )
        )

    if not any(
        char.isdigit()
        for char in password
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Password must contain at least "
                "one number"
            )
        )

    if not any(
        unicodedata.category(char)[0]
        in {"P", "S"}
        for char in password
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Password must contain at least "
                "one special character"
            )
        )
    
def hash_password(password: str) -> str:
    validate_new_password(
        password
    )

    return pwd_context.hash(
        password
    )

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(
            plain_password,
            hashed_password
        )

    except (
        ValueError,
        TypeError
    ):
        return False

def create_access_token(data: dict, expires_delta: timedelta | None = None, issued_at: datetime | None = None):
    to_encode = data.copy()

    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(days=7)

    iat = issued_at or datetime.now(timezone.utc)
    to_encode.update({"exp": expire, "iat": iat})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

def get_current_user(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get("fastsign_token")

    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        if payload.get("type") != "session":
            raise HTTPException(status_code=401, detail="Invalid token type")
    except ExpiredSignatureError:
        response.delete_cookie("fastsign_token", path="/", httponly=True, secure=True, samesite="strict")
        raise HTTPException(
            status_code=401,
            detail="session_inactive_expired",
            headers={"Set-Cookie": response.headers["set-cookie"]}
        )
    except (JWTError, Exception):
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        token_session_version = int(payload["sv"])
        issued_at = int(payload["iat"])
        original_iat = datetime.fromtimestamp(issued_at, tz=timezone.utc)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise HTTPException(status_code=401, detail="Invalid session metadata")

    if original_iat > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(status_code=401, detail="Invalid session timestamp")

    current_session_version = (
        user.session_version or 0
    )

    if (
        token_session_version
        != current_session_version
    ):
        response.delete_cookie(
            key="fastsign_token",
            path="/",
            httponly=True,
            secure=True,
            samesite="strict"
        )

        cookie_header = response.headers.get("set-cookie")

        raise HTTPException(
            status_code=401,
            detail="session_invalidated",
            headers=(
                {"Set-Cookie": cookie_header}
                if cookie_header
                else None
            )
        )

    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified")

    if datetime.now(timezone.utc) - original_iat > timedelta(days=SESSION_ABSOLUTE_CAP_DAYS):
        response.delete_cookie(
            key="fastsign_token",
            path="/",
            httponly=True,
            secure=True,
            samesite="strict"
        )

        cookie_header = response.headers.get("set-cookie")

        raise HTTPException(
            status_code=401,
            detail="session_max_age_exceeded",
            headers={
                "Set-Cookie": cookie_header
            } if cookie_header else None
        )

    new_token = create_access_token(
        data={
            "sub": user.email,
            "type": "session",
            "sv": current_session_version
        },
        expires_delta=timedelta(days=7),
        issued_at=original_iat
    )
    response.set_cookie(
        key="fastsign_token",
        value=new_token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=SESSION_ABSOLUTE_CAP_DAYS * 24 * 60 * 60
    )

    return user