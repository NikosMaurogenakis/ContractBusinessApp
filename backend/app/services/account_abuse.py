from datetime import (
    datetime,
    timedelta,
    timezone
)

from sqlalchemy.orm import Session

from app.db import models


CREATION_HOURLY_LIMIT = 100
CREATION_DAILY_LIMIT = 250

CREATION_OPERATION_TYPES = {
    "document_upload",
    "template_upload",
    "template_use"
}


class AccountCreationLimitExceeded(
    Exception
):
    def __init__(
        self,
        message: str,
        retry_after: int
    ):
        super().__init__(message)

        self.retry_after = retry_after


def reserve_account_creations(
    db: Session,
    user_id: str,
    operations: list[str]
):
    if not operations:
        return

    invalid_operations = [
        operation
        for operation in operations
        if operation
        not in CREATION_OPERATION_TYPES
    ]

    if invalid_operations:
        raise ValueError(
            "Unsupported creation operation"
        )

    now = datetime.now(timezone.utc)

    hour_ago = (
        now
        - timedelta(hours=1)
    )

    day_ago = (
        now
        - timedelta(hours=24)
    )

    try:
        # Lock this account while checking
        # and reserving its quota.
        user = (
            db.query(models.User)
            .filter(
                models.User.id == user_id
            )
            .with_for_update()
            .first()
        )

        if not user:
            raise ValueError(
                "User not found"
            )

        hourly_count = (
            db.query(
                models.AccountCreationEvent
            )
            .filter(
                models.AccountCreationEvent.user_id
                == user_id,
                models.AccountCreationEvent.operation_type.in_(
                    CREATION_OPERATION_TYPES
                ),
                models.AccountCreationEvent.created_at
                >= hour_ago
            )
            .count()
        )

        if (
            hourly_count
            + len(operations)
            > CREATION_HOURLY_LIMIT
        ):
            raise AccountCreationLimitExceeded(
                "Hourly account safety limit reached. Please try again later.",
                3600
            )

        daily_count = (
            db.query(
                models.AccountCreationEvent
            )
            .filter(
                models.AccountCreationEvent.user_id
                == user_id,
                models.AccountCreationEvent.operation_type.in_(
                    CREATION_OPERATION_TYPES
                ),
                models.AccountCreationEvent.created_at
                >= day_ago
            )
            .count()
        )

        if (
            daily_count
            + len(operations)
            > CREATION_DAILY_LIMIT
        ):
            raise AccountCreationLimitExceeded(
                "Daily account safety limit reached. Please try again later or contact support.",
                86400
            )

        db.add_all([
            models.AccountCreationEvent(
                user_id=user_id,
                operation_type=operation
            )
            for operation in operations
        ])

        # Commit deliberately:
        # rate-limit attempts remain counted
        # even if the later operation fails.
        db.commit()

    except AccountCreationLimitExceeded:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise