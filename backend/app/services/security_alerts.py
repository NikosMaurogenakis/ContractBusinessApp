"""Account security audit records and mock out-of-band alerts."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets

from fastapi import Request, Response
from sqlalchemy.orm import Session
from sqlalchemy import case, select
from app.core.config import settings
from app.db import models
from app.services.auth_abuse import count_auth_events

DEVICE_COOKIE = "fastsign_device"
DEVICE_AGE_SECONDS = 180 * 24 * 60 * 60


def _ip(request: Request) -> str:
    # Do not trust X-Forwarded-For directly. Configure a trusted reverse proxy in production.
    return request.client.host if request.client else "unknown"


def _device_label(request: Request) -> str:
    ua = request.headers.get("user-agent", "")[:500]
    browser = next((name for match, name in (
        ("Edg/", "Edge"), ("Firefox/", "Firefox"),
        ("Chrome/", "Chrome"), ("Safari/", "Safari")
    ) if match in ua), "Browser")
    system = next((name for match, name in (
        ("Windows", "Windows"), ("Macintosh", "macOS"),
        ("Android", "Android"), ("iPhone", "iOS"),
        ("iPad", "iPadOS"), ("Linux", "Linux")
    ) if match in ua), "Unknown device")
    return f"{browser} on {system}"

def _mock_alert(user: models.User, title: str, message: str) -> None:
    # In production replace ONLY this function with the transactional email provider.
    print("\n--- MOCK SECURITY EMAIL ---", flush=True)
    print(f"To: {user.email}", flush=True)
    print(f"Subject: FastSign security alert — {title}", flush=True)
    print(message, flush=True)
    print("If you do not recognize this activity, reset your password and revoke all sessions.", flush=True)
    print("---------------------------\n", flush=True)

SECURITY_EVENT_LIMIT = 100

def trim_security_events(db: Session, user_id: str) -> int:
    event = models.AccountSecurityEvent

    priority = case(
        (event.event_type == "repeated_failed_logins", 3),
        (event.event_type == "new_device", 1),
        (event.event_type == "sign_in", 0),
        else_=2
    )

    keep_ids = (
        select(event.id)
        .where(event.user_id == user_id)
        .order_by(priority.desc(), event.created_at.desc(), event.id.desc())
        .limit(SECURITY_EVENT_LIMIT)
    )

    return db.query(event).filter(
        event.user_id == user_id,
        ~event.id.in_(keep_ids)
    ).delete(synchronize_session=False)

def record_event(db: Session, user: models.User, request: Request,
                 event_type: str, details: str, *, alert: bool = False,
                 cooldown_hours: int = 0) -> None:
    now = datetime.now(timezone.utc)
    db.query(models.User).filter(models.User.id == user.id).with_for_update().one()

    if cooldown_hours:
        recent = db.query(models.AccountSecurityEvent.id).filter(
            models.AccountSecurityEvent.user_id == user.id,
            models.AccountSecurityEvent.event_type == event_type,
            models.AccountSecurityEvent.created_at >= now - timedelta(hours=cooldown_hours)
        ).first()
        if recent:
            db.rollback()
            return
    db.add(models.AccountSecurityEvent(
        user_id=user.id, event_type=event_type, details=details[:255],
        ip_address=_ip(request)[:64], device_label=_device_label(request),
        created_at=now
    ))
    db.flush()
    trim_security_events(db, user.id)
    db.commit()

    if alert:
        _mock_alert(user, event_type.replace("_", " ").title(), details)


def warn_repeated_failures(db: Session, user: models.User, request: Request, email: str) -> None:
    if count_auth_events(db, email, "login_failure", minutes=15) >= 5:
        record_event(db, user, request, "repeated_failed_logins",
                     "Multiple unsuccessful sign-in attempts were detected. This does not prove account access.",
                     alert=True, cooldown_hours=24)


def recognize_login_device(db: Session, user: models.User, request: Request, response: Response) -> None:
    raw = request.cookies.get(DEVICE_COOKIE, "")
    if not raw or len(raw) > 128:
        raw = secrets.token_urlsafe(32)
    digest = hmac.new(str(settings.SECRET_KEY).encode("utf-8"),
                      f"{user.id}:{raw}".encode("utf-8"), hashlib.sha256).hexdigest()
    # Serialize simultaneous logins for the same account.
    db.query(models.User).filter(models.User.id == user.id).with_for_update().one()
    device = db.query(models.KnownLoginDevice).filter(
        models.KnownLoginDevice.user_id == user.id,
        models.KnownLoginDevice.device_hash == digest).first()
    new_device = device is None
    if device is None:
        db.add(models.KnownLoginDevice(
            user_id=user.id, device_hash=digest,
            device_label=_device_label(request), last_seen_at=datetime.now(timezone.utc)))
    else:
        device.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    response.set_cookie(key=DEVICE_COOKIE, value=raw, max_age=DEVICE_AGE_SECONDS,
                        httponly=True, secure=True, samesite="strict", path="/")
    record_event(db, user, request, "sign_in", "Successful account sign-in")
    if new_device:
        record_event(db, user, request, "new_device",
                     f"Successful sign-in from a new browser: {_device_label(request)}.", alert=True)
