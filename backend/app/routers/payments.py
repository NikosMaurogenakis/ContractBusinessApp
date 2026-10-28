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
from app.services.realtime import notify_document_event
from app.services.email_service import send_payment_received_email_mock
from app.routers.documents import (
    _get_signing_session,
    _require_document_editable
)

router = APIRouter(
    prefix="/api/payments",
    tags=["Payments"]
)

ZERO_DECIMAL_CURRENCIES = {
    "bif", "clp", "djf", "gnf", "jpy", "kmf",
    "krw", "mga", "pyg", "rwf", "vnd",
    "vuv", "xaf", "xof", "xpf"
}

WHOLE_AMOUNT_ONLY_CURRENCIES = ZERO_DECIMAL_CURRENCIES | {"isk", "ugx"}

def _currency_factor(currency: str) -> int:
    return 1 if currency.lower() in ZERO_DECIMAL_CURRENCIES else 100

MINIMUM_CHARGE_AMOUNTS = {
    "aed": "2", "ars": "0.50", "aud": "0.50", "brl": "0.50",
    "cad": "0.50", "chf": "0.50", "cop": "0.50", "czk": "15",
    "dkk": "2.50", "eur": "0.50", "gbp": "0.30", "hkd": "4",
    "huf": "175", "idr": "0.50", "ils": "0.50", "inr": "0.50",
    "jpy": "50", "krw": "50", "mxn": "10", "myr": "2",
    "nok": "3", "nzd": "0.50", "php": "0.50", "pln": "2",
    "ron": "2", "rub": "0.50", "sek": "3", "sgd": "0.50",
    "thb": "10", "usd": "0.50", "zar": "0.50"
}

class PaymentRequestBody(BaseModel):
    amount: Decimal = Field(
        gt=Decimal("0"),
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

class ConnectOnboardBody(BaseModel):
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")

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
            f"{payment.amount_cents:.0f}"
            if _currency_factor(payment.currency) == 1
            else f"{payment.amount_cents / 100:.2f}"
        ),
        "currency": payment.currency.upper(),
        "minimum_amount": MINIMUM_CHARGE_AMOUNTS.get(payment.currency.lower()),
        "description": payment.description,
        "status": payment.status,
        "paid_at": (
            payment.paid_at.isoformat()
            if payment.paid_at
            else None
        )
    }

def _notify_payment_received(
    db: Session,
    payment: models.DocumentPayment
) -> None:

    try:
        document = (
            db.query(models.Document)
            .filter(models.Document.id == payment.document_id)
            .first()
        )

        if not document or not document.owner:
            return

        owner = document.owner

        if not (
            owner.email_notifications
            and owner.payment_received_notifications
        ):
            return

        details = _payment_response(payment)

        send_payment_received_email_mock(
            receiver_email=owner.email,
            payer_email=document.signer_email,
            doc_title=document.title,
            amount=details["amount"],
            currency=details["currency"],
            payment_id=payment.id
        )

    except Exception as exc:
        print(
            f"Payment email notification error: {exc}",
            flush=True
        )

def _record_payment_received_activity(
    db: Session,
    payment: models.DocumentPayment
) -> None:
    existing = db.query(models.DocumentActivity.id).filter(
        models.DocumentActivity.document_id == payment.document_id,
        models.DocumentActivity.event_type == "payment_received"
    ).first()

    if existing:
        return

    document = db.query(models.Document).filter(
        models.Document.id == payment.document_id
    ).first()

    if not document:
        return

    db.add(models.DocumentActivity(
        document_id=document.id,
        event_type="payment_received",
        actor_email=document.signer_email
    ))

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

def _require_safe_connect_account(account_id: str):
    try:
        account = stripe.StripeClient(settings.STRIPE_SECRET_KEY).v2.core.accounts.retrieve(
            account_id, {"include": ["defaults"]}
        )
    except stripe.error.StripeError as exc:
        raise HTTPException(status_code=502, detail=exc.user_message or "Could not verify Stripe account responsibilities.")

    account_data = account.to_dict()
    responsibilities = (account_data.get("defaults") or {}).get("responsibilities") or {}

    if (account_data.get("dashboard") != "full"
        or responsibilities.get("fees_collector") != "stripe"
        or responsibilities.get("losses_collector") != "stripe"):
        raise HTTPException(status_code=409, detail="This Stripe account uses an unsupported fee or liability configuration.")

    return account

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

    account_data = _require_safe_connect_account(account_id).to_dict()
    currency = str((account_data.get("defaults") or {}).get("currency") or "").lower()

    if len(currency) != 3 or not currency.isalpha():
        raise HTTPException(status_code=409, detail="Stripe account default currency is unavailable.")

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

    return account_id, currency

def _retire_checkout_session(payment: models.DocumentPayment):
    session_id = payment.stripe_checkout_session_id
    if not session_id:
        return

    try:
        session = stripe.checkout.Session.retrieve(
            session_id,
            stripe_account=payment.stripe_connected_account_id
        )

        if session.payment_status == "paid":
            raise HTTPException(
                status_code=409,
                detail="This payment has already been completed. Refresh its status."
            )

        if session.status == "complete" and payment.status != "failed":
            raise HTTPException(
                status_code=409,
                detail="A payment may still be processing. Please try again later."
            )

        if session.status == "open":
            stripe.checkout.Session.expire(
                session_id,
                stripe_account=payment.stripe_connected_account_id
            )

    except stripe.error.StripeError as exc:
        raise HTTPException(
            status_code=502,
            detail=exc.user_message or "Could not safely close the previous checkout."
        )

    payment.stripe_checkout_session_id = None

@router.get("/connect/countries")
def get_connect_countries(current_user: models.User = Depends(get_current_user)):
    _require_pro(current_user)
    try:
        specs = stripe.CountrySpec.list(limit=100, api_key=settings.STRIPE_SECRET_KEY)
        countries = sorted({item.id.upper() for item in specs.auto_paging_iter()})
        return {"countries": countries}
    except stripe.error.StripeError:
        raise HTTPException(status_code=502, detail="Could not load Stripe countries.")
    
@router.post("/connect/onboard")
def create_connect_onboarding(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
    body: ConnectOnboardBody | None = None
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
            _require_safe_connect_account(account_id)

        except stripe.error.InvalidRequestError:
            _clear_missing_connect_account(
                db,
                current_user
            )

            account_id = None

    if not account_id:
        country = (body.country or "").lower() if body else ""

        if not country:
            raise HTTPException(status_code=400, detail="Select your business registration country.")
        try:
            account = stripe.StripeClient(settings.STRIPE_SECRET_KEY).v2.core.accounts.create({
                "contact_email": current_user.email,
                "dashboard": "full",
                "identity": {"country": country},
                "configuration": {
                    "merchant": {
                        "capabilities": {
                            "card_payments": {"requested": True}
                        }
                    }
                },
                "defaults": {
                    "responsibilities": {
                        "fees_collector": "stripe",
                        "losses_collector": "stripe"
                    }
                },
                "metadata": {"fastsign_user_id": str(current_user.id)},
                "include": ["defaults", "configuration.merchant"]
            })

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

        _require_safe_connect_account(account_id)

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

    account_data = _require_safe_connect_account(account_id).to_dict()
    currency = (account_data.get("defaults") or {}).get("currency")
    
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
        ),
        "currency": currency.upper() if currency else None,
        "minimum_amount": MINIMUM_CHARGE_AMOUNTS.get(currency.lower()) if currency else None,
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

    try:
        _require_document_editable(document)
        can_edit = True
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        can_edit = False

    if not document.payment:
        return {
            "payment": None,
            "can_edit": can_edit
        }

    return {
        "payment": _payment_response(document.payment),
        "can_edit": can_edit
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

    _require_document_editable(document)

    connected_account_id, account_currency = _get_ready_connect_account(db, current_user)

    payment = document.payment

    if payment and payment.stripe_connected_account_id != connected_account_id:
        raise HTTPException(
            status_code=409,
            detail="This payment request belongs to another Stripe account. Remove it before creating a new one."
        )

    currency = payment.currency.lower() if payment else account_currency
    factor = _currency_factor(currency)

    minimum = MINIMUM_CHARGE_AMOUNTS.get(currency)

    if minimum is not None and data.amount < Decimal(minimum):
        raise HTTPException(
            status_code=400,
            detail=f"Minimum payment amount is {minimum} {currency.upper()}."
        )

    if currency in WHOLE_AMOUNT_ONLY_CURRENCIES and data.amount != data.amount.to_integral_value():
        raise HTTPException(status_code=400, detail="This currency does not support decimal amounts.")

    amount_cents = int(data.amount * factor)

    if amount_cents > 99_999_999:
        raise HTTPException(status_code=400, detail="Payment amount exceeds Stripe's supported limit.")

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

        _retire_checkout_session(payment)

        payment.amount_cents = (
            amount_cents
        )

        payment.currency = currency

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
            currency=currency,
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

    _require_document_editable(document)

    payment = document.payment

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="No payment request was found."
        )

    if payment.status in {"paid", "refunded"}:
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

    _retire_checkout_session(payment)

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

    payment = (
        db.query(models.DocumentPayment)
        .filter(models.DocumentPayment.document_id == document.id)
        .with_for_update()
        .first()
    )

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

    _require_safe_connect_account(account_id)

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

                _record_payment_received_activity(db, payment)

                db.commit()

                _notify_payment_received(db, payment)

                return {
                    "paid": True,
                    "url": None
                }
            
            if existing_session.status == "complete" and payment.status != "failed":
                payment.status = "processing"
                db.commit()
                raise HTTPException(
                    status_code=409,
                    detail="The previous payment is still being processed."
                )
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
            ).to_dict()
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
        not payment.stripe_checkout_session_id
        or session.get("id") != payment.stripe_checkout_session_id
    ):
        return {
            "status": "ignored"
        }

    if payment.status == "paid":
        return {"status": "ok"}

    if payment.status == "failed" and event_type == "checkout.session.completed" and session.get("payment_status") != "paid":
        return {"status": "ok"}

    previous_status = payment.status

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

    status_changed = payment.status != previous_status
    newly_paid = previous_status != "paid" and payment.status == "paid"
    document_id = payment.document_id if status_changed else None

    if previous_status != "paid" and payment.status == "paid":
        _record_payment_received_activity(db, payment)

    db.commit()

    if newly_paid:
        _notify_payment_received(db, payment)

    if status_changed:
        document = db.query(models.Document).filter(models.Document.id == document_id).first()
        if document:
            await notify_document_event(document.owner_id, document.secure_token, "payment_updated")

    return {
        "status": "ok"
    }