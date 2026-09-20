from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from jose import jwt, JWTError
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings
from app.db.database import get_db
from app.db import models

SESSION_ABSOLUTE_CAP_DAYS = 60

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
limiter = Limiter(key_func=get_remote_address)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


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
    except (JWTError, Exception):
        raise HTTPException(status_code=401, detail="Could not validate credentials")

    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified")

    iat_raw = payload.get("iat")
    original_iat = datetime.fromtimestamp(iat_raw, tz=timezone.utc) if iat_raw else datetime.now(timezone.utc)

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
        data={"sub": user.email, "type": "session"},
        expires_delta=timedelta(days=7),
        issued_at=original_iat
    )
    response.set_cookie(
        key="fastsign_token",
        value=new_token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=7 * 24 * 60 * 60
    )

    return user