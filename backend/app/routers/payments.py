from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request
)
from sqlalchemy.orm import Session
import stripe
from decimal import Decimal
from datetime import datetime, timezone
from pydantic import (
    BaseModel,
    Field,
    field_validator
)
from app.db import models
from app.db.database import get_db
from app.core.config import settings
from app.core.security import get_current_user
from app.routers.documents import (
    _get_signing_session
)


router = APIRouter(
    prefix="/api/payments",
    tags=["Payments"]
)

class PaymentRequestBody(BaseModel):
    amount: Decimal = Field(
        ge=Decimal("0.50"),
        le=Decimal("1000000.00"),
        max_digits=9,
        decimal_places=2
    )

    description: str | None = Field(
        default=None,
        max_length=200
    )

    @field_validator("description")
    @classmethod
    def clean_description(
        cls,
        value: str | None
    ):
        if value is None:
            return None

        value = value.strip()

        return value or None
    
def _require_pro(
    user: models.User
):
    if user.subscription_plan != "pro":
        raise HTTPException(
            status_code=403,
            detail=(
                "Collect Payments is available "
                "on the Pro plan."
            )
        )


def _clear_missing_connect_account(
    db: Session,
    user: models.User
):
    user.stripe_connect_account_id = None
    db.commit()

def _payment_response(
    payment: models.DocumentPayment
):
    return {
        "id": payment.id,
        "amount_cents": payment.amount_cents,
        "amount": (
            f"{payment.amount_cents / 100:.2f}"
        ),
        "currency": payment.currency.upper(),
        "description": payment.description,
        "status": payment.status,
        "paid_at": (
            payment.paid_at.isoformat()
            if payment.paid_at
            else None
        )
    }

def _ensure_document_can_collect_payment(
    document: models.Document
):
    if document.status == "signed":
        raise HTTPException(
            status_code=400,
            detail=(
                "A payment request cannot be added "
                "to an already-signed agreement."
            )
        )

    if document.status == "cancelled":
        raise HTTPException(
            status_code=400,
            detail=(
                "A payment request cannot be added "
                "to a cancelled agreement."
            )
        )

    if document.status == "declined":
        raise HTTPException(
            status_code=400,
            detail=(
                "A payment request cannot be added "
                "to a declined agreement."
            )
        )

    if (
        document.expires_on
        and datetime.now(
            timezone.utc
        ).date() > document.expires_on
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "A payment request cannot be added "
                "to an expired agreement."
            )
        )

    if document.signers:
        raise HTTPException(
            status_code=400,
            detail=(
                "Payment collection currently supports "
                "single-recipient agreements only."
            )
        )

    if not document.signer_email:
        raise HTTPException(
            status_code=400,
            detail=(
                "Assign a recipient before adding "
                "a payment request."
            )
        )

def _get_ready_connect_account(
    db: Session,
    user: models.User
) -> str:
    account_id = (
        user.stripe_connect_account_id
    )

    if not account_id:
        raise HTTPException(
            status_code=409,
            detail=(
                "Connect your Stripe account before "
                "collecting payments."
            )
        )

    try:
        account = stripe.Account.retrieve(
            account_id
        )

    except stripe.error.InvalidRequestError:
        user.stripe_connect_account_id = None
        db.commit()

        raise HTTPException(
            status_code=409,
            detail=(
                "Your Stripe connection is no longer "
                "available. Please reconnect Stripe."
            )
        )

    except stripe.error.StripeError:
        raise HTTPException(
            status_code=502,
            detail=(
                "Stripe account status could not "
                "be verified."
            )
        )

    if not (
        account.charges_enabled
        and account.payouts_enabled
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "Complete Stripe onboarding before "
                "collecting payments."
            )
        )

    return account_id

@router.post("/connect/onboard")
def create_connect_onboarding(
    current_user: models.User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db)
):
    _require_pro(current_user)

    account_id = (
        current_user
        .stripe_connect_account_id
    )

    if account_id:
        try:
            stripe.Account.retrieve(
                account_id
            )

        except stripe.error.InvalidRequestError:
            _clear_missing_connect_account(
                db,
                current_user
            )

            account_id = None

    if not account_id:
        try:
            account = stripe.Account.create(
                type="express",

                email=current_user.email,

                capabilities={
                    "card_payments": {
                        "requested": True
                    },
                    "transfers": {
                        "requested": True
                    }
                },

                metadata={
                    "fastsign_user_id":
                        str(current_user.id)
                }
            )

        except stripe.error.StripeError as exc:
            raise HTTPException(
                status_code=502,
                detail=(
                    exc.user_message
                    or
                    "Could not create Stripe account."
                )
            )

        account_id = account.id

        current_user.stripe_connect_account_id = (
            account_id
        )

        db.commit()

    try:
        account_link = (
            stripe.AccountLink.create(
                account=account_id,
                refresh_url=(
                    f"{settings.FRONTEND_URL}"
                    "/settings.html"
                    "?stripe_connect=refresh"
                ),
                return_url=(
                    f"{settings.FRONTEND_URL}"
                    "/settings.html"
                    "?stripe_connect=return"
                ),
                type="account_onboarding"
            )
        )

    except stripe.error.StripeError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                exc.user_message
                or
                "Could not start Stripe onboarding."
            )
        )

    return {
        "url": account_link.url
    }


@router.get("/connect/status")
def get_connect_status(
    current_user: models.User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db)
):
    account_id = (
        current_user
        .stripe_connect_account_id
    )

    if not account_id:
        return {
            "connected": False,
            "details_submitted": False,
            "charges_enabled": False,
            "payouts_enabled": False,
            "ready_for_payments": False
        }

    try:
        account = stripe.Account.retrieve(
            account_id
        )

    except stripe.error.InvalidRequestError:
        _clear_missing_connect_account(
            db,
            current_user
        )

        return {
            "connected": False,
            "details_submitted": False,
            "charges_enabled": False,
            "payouts_enabled": False,
            "ready_for_payments": False
        }

    except stripe.error.StripeError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                exc.user_message
                or
                "Could not check Stripe account."
            )
        )

    return {
        "connected": True,
        "details_submitted": bool(
            account.details_submitted
        ),
        "charges_enabled": bool(
            account.charges_enabled
        ),
        "payouts_enabled": bool(
            account.payouts_enabled
        ),
        "ready_for_payments": bool(
            account.charges_enabled
            and account.payouts_enabled
        )
    }

@router.get(
    "/documents/{secure_token}"
)
def get_document_payment(
    secure_token: str,
    current_user: models.User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db)
):
    document = (
        db.query(models.Document)
        .filter(
            models.Document.secure_token
            == secure_token,
            models.Document.owner_id
            == current_user.id,
            models.Document.is_deleted
            == False
        )
        .first()
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Agreement not found."
        )

    if not document.payment:
        return {
            "payment": None
        }

    return {
        "payment":
            _payment_response(
                document.payment
            )
    }

@router.put(
    "/documents/{secure_token}"
)
def set_document_payment(
    secure_token: str,
    data: PaymentRequestBody,
    current_user: models.User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db)
):
    _require_pro(current_user)

    document = (
        db.query(models.Document)
        .filter(
            models.Document.secure_token
            == secure_token,
            models.Document.owner_id
            == current_user.id,
            models.Document.is_deleted
            == False
        )
        .with_for_update()
        .first()
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Agreement not found."
        )

    _ensure_document_can_collect_payment(
        document
    )

    connected_account_id = (
        _get_ready_connect_account(
            db,
            current_user
        )
    )

    amount_cents = int(
        data.amount * Decimal("100")
    )

    payment = document.payment

    if payment:
        if payment.status == "paid":
            raise HTTPException(
                status_code=409,
                detail=(
                    "A completed payment cannot "
                    "be modified."
                )
            )

        if payment.status == "processing":
            raise HTTPException(
                status_code=409,
                detail=(
                    "This payment is currently "
                    "being processed."
                )
            )

        payment.amount_cents = (
            amount_cents
        )

        payment.currency = "eur"

        payment.description = (
            data.description
        )

        payment.status = "unpaid"

        payment.stripe_connected_account_id = (
            connected_account_id
        )

    else:
        payment = models.DocumentPayment(
            document_id=document.id,
            amount_cents=amount_cents,
            currency="eur",
            description=data.description,
            status="unpaid",
            stripe_connected_account_id=(
                connected_account_id
            )
        )

        db.add(payment)

    db.commit()
    db.refresh(payment)

    return {
        "message":
            "Payment request saved.",
        "payment":
            _payment_response(payment)
    }

@router.delete(
    "/documents/{secure_token}"
)
def delete_document_payment(
    secure_token: str,
    current_user: models.User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db)
):
    document = (
        db.query(models.Document)
        .filter(
            models.Document.secure_token
            == secure_token,
            models.Document.owner_id
            == current_user.id,
            models.Document.is_deleted
            == False
        )
        .with_for_update()
        .first()
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Agreement not found."
        )

    payment = document.payment

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="No payment request was found."
        )

    if payment.status == "paid":
        raise HTTPException(
            status_code=409,
            detail=(
                "A completed payment record "
                "cannot be removed."
            )
        )

    if payment.status == "processing":
        raise HTTPException(
            status_code=409,
            detail=(
                "A payment currently being processed "
                "cannot be removed."
            )
        )

    db.delete(payment)
    db.commit()

    return {
        "message":
            "Payment request removed."
    }

@router.post(
    "/documents/{secure_token}/checkout"
)
def create_document_checkout(
    secure_token: str,
    request: Request,
    db: Session = Depends(get_db)
):
    document = (
        db.query(models.Document)
        .filter(
            models.Document.secure_token
            == secure_token,
            models.Document.is_deleted
            == False
        )
        .with_for_update()
        .first()
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Agreement not found."
        )

    if document.signers:
        raise HTTPException(
            status_code=400,
            detail=(
                "Payment collection currently "
                "supports single-recipient "
                "agreements only."
            )
        )

    if not document.signer_email:
        raise HTTPException(
            status_code=400,
            detail=(
                "This agreement does not have "
                "a payment recipient."
            )
        )

    signing_session = (
        _get_signing_session(
            request,
            document
        )
    )

    if not signing_session:
        raise HTTPException(
            status_code=403,
            detail=(
                "Invalid or missing "
                "signing session."
            )
        )

    if document.status != "signed":
        raise HTTPException(
            status_code=409,
            detail=(
                "The agreement must be signed "
                "before payment."
            )
        )

    payment = document.payment

    if not payment:
        raise HTTPException(
            status_code=404,
            detail=(
                "No payment request "
                "was found."
            )
        )

    if payment.status == "paid":
        return {
            "paid": True,
            "url": None
        }

    if payment.status == "processing":
        raise HTTPException(
            status_code=409,
            detail=(
                "This payment is already "
                "being processed."
            )
        )

    account_id = (
        payment
        .stripe_connected_account_id
    )

    if not account_id:
        raise HTTPException(
            status_code=409,
            detail=(
                "The sender's payment account "
                "is unavailable."
            )
        )

    if payment.stripe_checkout_session_id:
        try:
            existing_session = (
                stripe.checkout.Session.retrieve(
                    payment
                        .stripe_checkout_session_id,
                    stripe_account=account_id
                )
            )

            if (
                existing_session.status
                == "open"
                and existing_session.url
            ):
                return {
                    "paid": False,
                    "url":
                        existing_session.url
                }

            if (
                existing_session
                    .payment_status
                == "paid"
            ):
                payment.status = "paid"

                payment.stripe_payment_intent_id = (
                    existing_session
                    .payment_intent
                )

                payment.paid_at = (
                    datetime.now(
                        timezone.utc
                    )
                )

                db.commit()

                return {
                    "paid": True,
                    "url": None
                }

        except stripe.error.InvalidRequestError:
            pass

        except stripe.error.StripeError:
            raise HTTPException(
                status_code=502,
                detail=(
                    "Could not check the "
                    "existing Stripe checkout."
                )
            )

    metadata = {
        "fastsign_payment_id":
            str(payment.id),
        "fastsign_document_id":
            str(document.id)
    }

    try:
        checkout_session = (
            stripe.checkout.Session.create(
                mode="payment",

                payment_method_types=[
                    "card"
                ],

                customer_email=(
                    document.signer_email
                ),

                client_reference_id=(
                    str(payment.id)
                ),

                line_items=[
                    {
                        "price_data": {
                            "currency":
                                payment.currency,
                            "product_data": {
                                "name":
                                    document.title,
                                "description":
                                    (
                                        payment.description
                                        or
                                        "Agreement payment"
                                    )
                            },
                            "unit_amount":
                                payment.amount_cents
                        },
                        "quantity": 1
                    }
                ],

                metadata=metadata,

                payment_intent_data={
                    "metadata":
                        metadata
                },

                success_url=(
                    f"{settings.FRONTEND_URL}"
                    "/sign.html"
                    f"?token={secure_token}"
                    "&payment=success"
                ),

                cancel_url=(
                    f"{settings.FRONTEND_URL}"
                    "/sign.html"
                    f"?token={secure_token}"
                    "&payment=cancelled"
                ),

                stripe_account=account_id
            )
        )

    except stripe.error.StripeError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                exc.user_message
                or
                "Could not start payment."
            )
        )

    payment.stripe_checkout_session_id = (
        checkout_session.id
    )

    payment.status = "unpaid"

    db.commit()

    return {
        "paid": False,
        "url": checkout_session.url
    }

@router.post("/webhook")
async def stripe_connect_webhook(
    request: Request,
    db: Session = Depends(get_db)
):
    payload = await request.body()

    signature = request.headers.get(
        "stripe-signature"
    )

    if not signature:
        raise HTTPException(
            status_code=400,
            detail="Missing Stripe signature."
        )

    if not settings.STRIPE_CONNECT_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=500,
            detail=(
                "Stripe Connect webhook "
                "is not configured."
            )
        )

    try:
        event = (
            stripe.Webhook.construct_event(
                payload,
                signature,
                settings
                    .STRIPE_CONNECT_WEBHOOK_SECRET
            )
        )

    except (
        ValueError,
        stripe.error.SignatureVerificationError
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid Stripe webhook."
        )

    event_type = event["type"]

    supported_events = {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
        "checkout.session.async_payment_failed",
        "checkout.session.expired"
    }

    if event_type not in supported_events:
        return {
            "status": "ignored"
        }

    session = event["data"]["object"]

    metadata = (
        session.get("metadata")
        or {}
    )

    payment_id = metadata.get(
        "fastsign_payment_id"
    )

    if not payment_id:
        return {
            "status": "ignored"
        }

    payment = (
        db.query(
            models.DocumentPayment
        )
        .filter(
            models.DocumentPayment.id
            == payment_id
        )
        .with_for_update()
        .first()
    )

    if not payment:
        return {
            "status": "ignored"
        }

    event_account = event.get(
        "account"
    )

    if (
        not event_account
        or event_account
            != payment
                .stripe_connected_account_id
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "Stripe account mismatch."
            )
        )

    if (
        payment
            .stripe_checkout_session_id
        and session.get("id")
            != payment
                .stripe_checkout_session_id
    ):
        return {
            "status": "ignored"
        }

    if (
        event_type
        in {
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded"
        }
    ):
        if (
            session.get(
                "payment_status"
            )
            == "paid"
            or event_type
                == (
                    "checkout.session."
                    "async_payment_succeeded"
                )
        ):
            payment.status = "paid"

            payment.paid_at = (
                payment.paid_at
                or datetime.now(
                    timezone.utc
                )
            )

            payment.stripe_payment_intent_id = (
                session.get(
                    "payment_intent"
                )
            )

        else:
            payment.status = (
                "processing"
            )

    elif (
        event_type
        == (
            "checkout.session."
            "async_payment_failed"
        )
    ):
        payment.status = "failed"

    elif (
        event_type
        == "checkout.session.expired"
    ):
        if payment.status != "paid":
            payment.status = "unpaid"

    db.commit()

    return {
        "status": "ok"
    }