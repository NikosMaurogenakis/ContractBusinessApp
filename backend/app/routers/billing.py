from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
import stripe
from app.db import models
from app.db.database import get_db
from app.schemas import billing as schemas
from app.core.config import settings
from app.core.security import get_current_user

router = APIRouter(prefix="/api/stripe", tags=["Billing"])

@router.post("/create-checkout-session")
def create_checkout_session(request: schemas.CheckoutRequest, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        price_id = settings.STRIPE_PRICE_ANNUAL if request.interval == "annual" else settings.STRIPE_PRICE_MONTHLY

        checkout_kwargs = {
            'locale': 'en',
            'billing_address_collection': 'required',
            'tax_id_collection': {'enabled': True},
            'mode': 'subscription',
            'line_items': [{'price': price_id, 'quantity': 1}],
            'success_url': f"{settings.FRONTEND_URL}/thanks.html?session_id={{CHECKOUT_SESSION_ID}}",
            'cancel_url': f"{settings.FRONTEND_URL}/settings.html",
            'client_reference_id': str(current_user.id)
        }

        if current_user.stripe_customer_id:
            checkout_kwargs['customer'] = current_user.stripe_customer_id
            checkout_kwargs['customer_update'] = {'address': 'auto', 'name': 'auto'}
        else:
            checkout_kwargs['customer_email'] = current_user.email

        try:
            session = stripe.checkout.Session.create(**checkout_kwargs)
            return {"url": session.url}
        except stripe.error.InvalidRequestError as e:
            if "No such customer" in str(e):
                current_user.stripe_customer_id = None
                db.commit()
                checkout_kwargs.pop('customer', None)
                checkout_kwargs.pop('customer_update', None)
                checkout_kwargs['customer_email'] = current_user.email
                session = stripe.checkout.Session.create(**checkout_kwargs)
                return {"url": session.url}
            raise e

    except stripe.error.StripeError as exc:
        print(
            f"Stripe checkout error: {type(exc).__name__}",
            flush=True
        )
        raise HTTPException(
            status_code=502,
            detail="Unable to start checkout. Please try again."
        )

    except Exception as exc:
        print(
            f"Unexpected checkout error: {type(exc).__name__}",
            flush=True
        )
        raise HTTPException(
            status_code=502,
            detail="Payment service temporarily unavailable."
        )

@router.post("/create-portal-session")
def create_portal_session(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user.stripe_customer_id:
        raise HTTPException(status_code=400, detail="No active subscription was found.")

    try:
        session = stripe.billing_portal.Session.create(
            customer=current_user.stripe_customer_id,
            return_url=f"{settings.FRONTEND_URL}/settings.html",
            locale='en'
        )
        return {"url": session.url}
    except stripe.error.InvalidRequestError as e:
        if "No such customer" in str(e):
            current_user.stripe_customer_id = None
            current_user.subscription_plan = "free"
            db.commit()
            raise HTTPException(status_code=400, detail="Billing profile not found. Your account has been reset to Free. Please refresh.")
        raise HTTPException(status_code=502, detail="Unable to open the billing portal right now.")
    except Exception as e:
        raise HTTPException(status_code=400, detail="An error occurred with the billing portal.")


def _active_subscription(customer_id: str):
    """Use current Stripe state, not an out-of-order webhook payload or UI flag."""
    allowed_prices = {settings.STRIPE_PRICE_MONTHLY, settings.STRIPE_PRICE_ANNUAL} - {None, ""}
    if not allowed_prices:
        raise HTTPException(status_code=503, detail="Subscription prices are not configured")

    subscriptions = stripe.Subscription.list(customer=customer_id, status="all", limit=100)
    for subscription in subscriptions.auto_paging_iter():
        if subscription.status not in {"active", "trialing"}:
            continue
        for item in subscription["items"]["data"]:
            price = item.to_dict().get("price") or {}
            if price.get("id") in allowed_prices:
                return subscription, price
    return None, None


def _sync_customer_entitlement(db: Session, user: models.User, customer_id: str):
    subscription, price = _active_subscription(customer_id)
    user.subscription_plan = "pro" if subscription else "free"
    if subscription and price:
        recurring = price.get("recurring") or {}
        user.billing_cycle = recurring.get("interval") or user.billing_cycle
    db.commit()


@router.post("/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, settings.STRIPE_WEBHOOK_SECRET)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid payload")
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid signature")

    if event['type'] == 'checkout.session.completed':
        session = event['data']['object'].to_dict()
        if session.get("mode") != "subscription":
            return {"status": "ignored"}

        user_id = session.get("client_reference_id")
        customer_id = session.get("customer")
        subscription_id = session.get("subscription")
        if not user_id or not customer_id or not subscription_id:
            return {"status": "ignored"}

        user = db.query(models.User).filter(models.User.id == str(user_id)).first()
        if not user or (user.stripe_customer_id and user.stripe_customer_id != customer_id):
            return {"status": "ignored"}

        assigned_to_other = db.query(models.User.id).filter(
            models.User.stripe_customer_id == customer_id,
            models.User.id != user.id
        ).first()
        if assigned_to_other:
            return {"status": "ignored"}

        # The signed event identifies a completed Checkout, but not necessarily
        # an active, valid subscription for one of our configured price IDs.
        stripe_subscription = stripe.Subscription.retrieve(subscription_id)
        if stripe_subscription.customer != customer_id:
            return {"status": "ignored"}
        if stripe_subscription.status not in {"active", "trialing"}:
            return {"status": "ignored"}
        allowed_prices = {settings.STRIPE_PRICE_MONTHLY, settings.STRIPE_PRICE_ANNUAL} - {None, ""}
        if not any((item.to_dict().get("price") or {}).get("id") in allowed_prices
           for item in stripe_subscription["items"]["data"]):
            return {"status": "ignored"}

        user.stripe_customer_id = customer_id
        _sync_customer_entitlement(db, user, customer_id)

    elif event['type'] in {'customer.subscription.updated', 'customer.subscription.deleted',
                           'customer.subscription.created'}:
        subscription = event['data']['object'].to_dict()
        customer_id = subscription.get("customer")
        if customer_id:
            user = db.query(models.User).filter(
                models.User.stripe_customer_id == customer_id
            ).first()
            if user:
                # Reconcile with Stripe live data, even when events arrive out of order.
                _sync_customer_entitlement(db, user, customer_id)

    return {"status": "success"}