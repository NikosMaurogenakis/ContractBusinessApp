import hashlib
import hmac

from datetime import (
    datetime,
    timedelta,
    timezone
)

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import models


AUTH_LIMITS = {
    "register_request": [
        (
            3,
            timedelta(hours=1),
            "Too many registration attempts for this email. Please try again later."
        ),
        (
            5,
            timedelta(hours=24),
            "Daily registration safety limit reached for this email. Please try again later."
        ),
    ],

    "login_failure": [
        (
            10,
            timedelta(minutes=15),
            "Too many unsuccessful login attempts. Please try again later."
        ),
        (
            30,
            timedelta(hours=24),
            "Daily login safety limit reached. Please try again later."
        ),
    ],

    "password_reset_request": [
        (
            3,
            timedelta(hours=1),
            "Too many password reset requests. Please try again later."
        ),
        (
            5,
            timedelta(hours=24),
            "Daily password reset safety limit reached. Please try again later."
        ),
    ],

    "verification_resend": [
        (
            3,
            timedelta(hours=1),
            "Too many verification requests. Please try again later."
        ),
        (
            5,
            timedelta(hours=24),
            "Daily verification safety limit reached. Please try again later."
        ),
    ],
    "admin_unlock_attempt": [
        (5, timedelta(minutes=15), "Too many admin verification attempts."),
        (20, timedelta(hours=24), "Daily admin verification limit reached.")
    ],
}


class AuthLimitExceeded(Exception):
    def __init__(
        self,
        message: str,
        retry_after: int
    ):
        super().__init__(message)
        self.retry_after = retry_after


def _subject_hash(subject: str) -> str:
    normalized = (
        str(subject)
        .strip()
        .lower()
    )

    return hmac.new(
        str(settings.SECRET_KEY).encode("utf-8"),
        normalized.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


def _lock_key(
    subject_hash: str,
    event_type: str
) -> int:
    digest = hashlib.sha256(
        f"{event_type}:{subject_hash}".encode(
            "utf-8"
        )
    ).digest()

    return (
        int.from_bytes(
            digest[:8],
            "big"
        )
        & 0x7FFFFFFFFFFFFFFF
    )


def reserve_auth_action(
    db: Session,
    subject: str,
    event_type: str
):
    limits = AUTH_LIMITS.get(
        event_type
    )

    if not limits:
        raise ValueError(
            f"Unsupported auth event type: "
            f"{event_type}"
        )

    now = datetime.now(timezone.utc)

    subject_hash = _subject_hash(
        subject
    )

    try:
        # PostgreSQL transaction-level lock.
        # Prevents concurrent requests from
        # racing through the same quota.
        db.execute(
            text(
                "SELECT "
                "pg_advisory_xact_lock(:key)"
            ),
            {
                "key": _lock_key(
                    subject_hash,
                    event_type
                )
            }
        )

        for (
            limit,
            window,
            message
        ) in limits:

            cutoff = now - window

            count = (
                db.query(
                    models.AuthSecurityEvent
                )
                .filter(
                    models.AuthSecurityEvent.subject_hash
                    == subject_hash,

                    models.AuthSecurityEvent.event_type
                    == event_type,

                    models.AuthSecurityEvent.created_at
                    >= cutoff
                )
                .count()
            )

            if count >= limit:
                raise AuthLimitExceeded(
                    message,
                    int(
                        window.total_seconds()
                    )
                )

        db.add(
            models.AuthSecurityEvent(
                subject_hash=subject_hash,
                event_type=event_type
            )
        )

        db.commit()

    except AuthLimitExceeded:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


def clear_auth_events(
    db: Session,
    subject: str,
    event_type: str
):
    subject_hash = _subject_hash(
        subject
    )

    (
        db.query(
            models.AuthSecurityEvent
        )
        .filter(
            models.AuthSecurityEvent.subject_hash
            == subject_hash,

            models.AuthSecurityEvent.event_type
            == event_type
        )
        .delete(
            synchronize_session=False
        )
    )

    db.commit()

def count_auth_events(db: Session, subject: str, event_type: str, *, minutes: int) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return db.query(models.AuthSecurityEvent).filter(
        models.AuthSecurityEvent.subject_hash == _subject_hash(subject),
        models.AuthSecurityEvent.event_type == event_type,
        models.AuthSecurityEvent.created_at >= cutoff
    ).count()