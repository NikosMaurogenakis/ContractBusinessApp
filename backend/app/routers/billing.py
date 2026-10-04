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

    except stripe.error.StripeError as e:
        print(f"Stripe API Error: {e.user_message or str(e)}")
        raise HTTPException(status_code=400, detail=e.user_message or str(e))
    except Exception as e:
        print(f"Server Error: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))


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
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail="An error occurred with the billing portal.")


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
        session = event['data']['object']

        if session.mode != "subscription":
            return {
                "status": "ignored"
            }

        user_id = session.client_reference_id
        stripe_customer_id = session.customer

        if user_id:
            user = db.query(models.User).filter(models.User.id == str(user_id)).first()
            if user:
                user.stripe_customer_id = stripe_customer_id
                user.subscription_plan = "pro"
                db.commit()
                if stripe_customer_id:
                    try:
                        stripe.Customer.modify(stripe_customer_id, preferred_locales=["en-US"])
                    except Exception:
                        pass
                print(f"The user {user.email} has been upgraded to PRO and set to English!")

    elif event['type'] == 'customer.subscription.updated':
        subscription = event['data']['object']
        stripe_customer_id = subscription.customer
        if stripe_customer_id:
            user = db.query(models.User).filter(models.User.stripe_customer_id == stripe_customer_id).first()
            if user:
                interval = subscription['items']['data'][0]['plan']['interval']
                user.billing_cycle = interval
                if subscription['status'] in ['active', 'trialing']:
                    user.subscription_plan = 'pro'
                elif subscription['status'] in ['past_due', 'unpaid', 'canceled']:
                    user.subscription_plan = 'free'
                db.commit()
                print(f"Webhook Updated: User {user.email} plan set to {user.subscription_plan} (Status: {subscription['status']})")

    elif event['type'] == 'customer.subscription.deleted':
        subscription = event['data']['object']
        stripe_customer_id = subscription.customer
        if stripe_customer_id:
            user = db.query(models.User).filter(models.User.stripe_customer_id == stripe_customer_id).first()
            if user:
                user.subscription_plan = "free"
                db.commit()
                print(f"The user {user.email} subscription ended. Downgraded to FREE.")

    return {"status": "success"}