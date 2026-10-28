import hashlib
import hmac

from collections import Counter
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import models


ACCOUNT_24H_LIMIT = 100

RECIPIENT_24H_LIMIT = 10
RECIPIENT_7D_LIMIT = 20

RESEND_ACCOUNT_24H_LIMIT = 50
RESEND_DOCUMENT_RECIPIENT_24H_LIMIT = 3
RESEND_COOLDOWN = timedelta(minutes=5)

ALLOWED_EMAIL_TYPES = {
    "invitation",
    "reminder",
    "resend",
    "verification",
    "password_reset",
    "expiration_update"
}

RATE_LIMITED_EMAIL_TYPES = ("resend", "expiration_update")

class OutboundEmailLimitExceeded(Exception):
    pass


def _recipient_hash(email: str) -> str:
    normalized_email = email.lower().strip()

    return hmac.new(
        str(settings.SECRET_KEY).encode("utf-8"),
        normalized_email.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()


def reserve_outbound_emails(
    db: Session,
    user_id: str,
    items: list[dict]
):
    if not items:
        return

    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)

    normalized_items = []

    for item in items:
        email_type = item["email_type"]

        if email_type not in ALLOWED_EMAIL_TYPES:
            raise ValueError(
                f"Unsupported outbound email type: {email_type}"
            )

        normalized_items.append({
            "document_id": item.get("document_id"),
            "recipient_hash": _recipient_hash(
                item["recipient_email"]
            ),
            "email_type": email_type
        })

    try:
        # Serializes quota reservations for this account.
        user = (
            db.query(models.User)
            .filter(models.User.id == user_id)
            .with_for_update()
            .first()
        )

        if not user:
            raise ValueError("User not found")

        account_count = (
            db.query(models.OutboundEmailEvent)
            .filter(
                models.OutboundEmailEvent.user_id == user_id,
                models.OutboundEmailEvent.created_at >= day_ago
            )
            .count()
        )

        if account_count + len(normalized_items) > ACCOUNT_24H_LIMIT:
            raise OutboundEmailLimitExceeded(
                "Daily email safety limit reached. Please try again later or contact support."
            )

        recipient_batch_counts = Counter(
            item["recipient_hash"]
            for item in normalized_items
        )

        for recipient_hash, batch_count in recipient_batch_counts.items():
            recipient_24h_count = (
                db.query(models.OutboundEmailEvent)
                .filter(
                    models.OutboundEmailEvent.user_id == user_id,
                    models.OutboundEmailEvent.recipient_hash == recipient_hash,
                    models.OutboundEmailEvent.created_at >= day_ago
                )
                .count()
            )

            if (
                recipient_24h_count + batch_count
                > RECIPIENT_24H_LIMIT
            ):
                raise OutboundEmailLimitExceeded(
                    "Too many emails have been sent to this recipient. Please try again later."
                )

            recipient_7d_count = (
                db.query(models.OutboundEmailEvent)
                .filter(
                    models.OutboundEmailEvent.user_id == user_id,
                    models.OutboundEmailEvent.recipient_hash == recipient_hash,
                    models.OutboundEmailEvent.created_at >= week_ago
                )
                .count()
            )

            if (
                recipient_7d_count + batch_count
                > RECIPIENT_7D_LIMIT
            ):
                raise OutboundEmailLimitExceeded(
                    "Weekly safety limit reached for this recipient. Please try again later."
                )

        resend_items = [
            item
            for item in normalized_items
            if item["email_type"] in RATE_LIMITED_EMAIL_TYPES
        ]

        if resend_items:
            resend_account_count = (
                db.query(models.OutboundEmailEvent)
                .filter(
                    models.OutboundEmailEvent.user_id == user_id,
                    models.OutboundEmailEvent.email_type.in_(RATE_LIMITED_EMAIL_TYPES),
                    models.OutboundEmailEvent.created_at >= day_ago
                )
                .count()
            )

            if (
                resend_account_count + len(resend_items)
                > RESEND_ACCOUNT_24H_LIMIT
            ):
                raise OutboundEmailLimitExceeded(
                    "Daily resend safety limit reached. Please try again later."
                )

            resend_batch_counts = Counter(
                (
                    item["document_id"],
                    item["recipient_hash"]
                )
                for item in resend_items
            )

            for (
                document_id,
                recipient_hash
            ), batch_count in resend_batch_counts.items():

                previous_resend_count = (
                    db.query(models.OutboundEmailEvent)
                    .filter(
                        models.OutboundEmailEvent.user_id == user_id,
                        models.OutboundEmailEvent.document_id == document_id,
                        models.OutboundEmailEvent.recipient_hash == recipient_hash,
                        models.OutboundEmailEvent.email_type.in_(RATE_LIMITED_EMAIL_TYPES),
                        models.OutboundEmailEvent.created_at >= day_ago
                    )
                    .count()
                )

                if (
                    previous_resend_count + batch_count
                    > RESEND_DOCUMENT_RECIPIENT_24H_LIMIT
                ):
                    raise OutboundEmailLimitExceeded(
                        "Resend limit reached for this agreement. Please try again later."
                    )

                last_resend = (
                    db.query(models.OutboundEmailEvent)
                    .filter(
                        models.OutboundEmailEvent.user_id == user_id,
                        models.OutboundEmailEvent.document_id == document_id,
                        models.OutboundEmailEvent.recipient_hash == recipient_hash,
                        models.OutboundEmailEvent.email_type.in_(RATE_LIMITED_EMAIL_TYPES)
                    )
                    .order_by(
                        models.OutboundEmailEvent.created_at.desc()
                    )
                    .first()
                )

                if last_resend:
                    last_created_at = last_resend.created_at

                    if last_created_at.tzinfo is None:
                        last_created_at = last_created_at.replace(
                            tzinfo=timezone.utc
                        )

                    if (
                        now - last_created_at
                        < RESEND_COOLDOWN
                    ):
                        raise OutboundEmailLimitExceeded(
                            "Please wait at least 5 minutes before resending this invitation."
                        )

        db.add_all([
            models.OutboundEmailEvent(
                user_id=user_id,
                document_id=item["document_id"],
                recipient_hash=item["recipient_hash"],
                email_type=item["email_type"]
            )
            for item in normalized_items
        ])

        # Commit the quota reservation before sending.
        db.commit()

    except OutboundEmailLimitExceeded:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise