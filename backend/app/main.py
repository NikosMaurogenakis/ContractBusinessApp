from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Depends, HTTPException, status, Request, Response
from fastapi.security import OAuth2PasswordBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, JSONResponse
from contextlib import asynccontextmanager
from sqlalchemy.orm import Session
from app import models, schemas, documents
from app.database import engine, get_db
from app.functions import *
from jose import jwt, JWTError, ExpiredSignatureError
from slowapi.errors import RateLimitExceeded
import asyncio, httpx, os, re, smtplib, jwt, stripe
from dotenv import load_dotenv
from disposable_email_domains import blocklist

load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):

    models.Base.metadata.create_all(bind=engine)
    
    asyncio.create_task(check_for_reminders())
    asyncio.create_task(cleanup_deleted_documents())
    print("Background reminder task started!")
    
    yield

    print("Shutting down FastSign...")


app = FastAPI(title="FastSign API", lifespan=lifespan)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
SUPER_ADMIN_EMAIL = os.getenv("SUPER_ADMIN_EMAIL")
FRONTEND_URL = os.getenv("FRONTEND_URL")
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
os.makedirs("uploads", exist_ok=True)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8080", "http://172.21.0.1:8080"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    
    response.headers["Content-Security-Policy"] = f"frame-ancestors 'self' {FRONTEND_URL}"
    
    response.headers["X-Content-Type-Options"] = "nosniff"
    
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    
    return response

async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "You've reached our hourly safety limit to prevent spam. Please try again in an hour, or contact support if you need high-volume automated sending."}
    )

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)

models.Base.metadata.create_all(bind=engine)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("3/hour")
async def register_user(request: Request, user: schemas.UserCreate, db: Session = Depends(get_db)):

    domain = user.email.split('@')[-1].lower()
    if domain in blocklist:
        raise HTTPException(
            status_code=400, 
            detail="Please use a valid email address (Gmail, Outlook, or a work email)."
        )

    RECAPTCHA_SECRET_KEY = os.getenv("RECAPTCHA_SECRET_KEY")
    if RECAPTCHA_SECRET_KEY:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://www.google.com/recaptcha/api/siteverify",
                data={
                    "secret": RECAPTCHA_SECRET_KEY,
                    "response": user.recaptcha_token
                }
            )
            result = response.json()
            if not result.get("success") or result.get("score", 0) < 0.5:
                raise HTTPException(status_code=400, detail="Security verification failed (Bot activity detected).")

            
    existing_user = db.query(models.User).filter(models.User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    hashed_pwd = pwd_context.hash(user.password[:72])

    new_user = models.User(
        full_name=user.full_name,
        email=user.email,
        hashed_password=hashed_pwd
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if request.headers.get("x-forwarded-for") else request.client.host
    new_log = models.ActivityLog(user_id=new_user.id, action="REGISTER", details="Account created", ip_address=client_ip)
    db.add(new_log)
    db.commit()

    verification_token = create_access_token(
        data={"sub": new_user.email, "type": "verify_email"},
        expires_delta=timedelta(minutes=30)
    )

    verify_url = f"{BACKEND_URL}/api/auth/verify?token={verification_token}"

    print(f"\n--- MOCK EMAIL (REGISTER) ---", flush=True)
    print(f"To: {new_user.email}", flush=True)
    print(f"Subject: Verify your FastSign account", flush=True)
    print(f"Link: {verify_url}", flush=True)
    print(f"-----------------------------\n", flush=True)

    return {
        "message": "User created successfully. Please check your email to verify.",
        "pending_email": new_user.email
    }

@app.post("/api/auth/login")
@limiter.limit("5/minute")
def login(
    request: Request,
    response: Response,
    user_credentials: schemas.UserLogin, 
    db: Session = Depends(get_db)
):
    user = db.query(models.User).filter(models.User.email == user_credentials.email).first()
    
    if not user or not verify_password(user_credentials.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
        
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email to log in. Check your inbox.")
        
    access_token = create_access_token(
        data={"sub": user.email, "type": "session"},
        expires_delta=timedelta(days=7)
    )

    client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if request.headers.get("x-forwarded-for") else request.client.host
    new_log = models.ActivityLog(user_id=user.id, action="LOGIN", details="User logged in", ip_address=client_ip)
    db.add(new_log)
    
    user.last_login = datetime.now(timezone.utc)
    db.commit()

    response.set_cookie(
        key="fastsign_token",
        value=access_token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=7 * 24 * 60 * 60 
    )

    # NOTE: the access_token is no longer echoed in the JSON body.
    # Auth is carried exclusively by the httponly cookie now, so it can't
    # be read by JS (protects against token theft via XSS). If your
    # frontend was reading `access_token` from this response and putting
    # it in an Authorization header, it needs to be updated to rely on
    # the cookie instead (make sure fetch/axios calls send credentials).
    return {
        "message": "Login successful",
        "full_name": user.full_name
    }

@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(
        "fastsign_token", 
        httponly=True, 
        secure=True, 
        samesite="strict"
    )
    return {"message": "Logged out successfully"}

@app.get("/api/auth/me")
def get_current_user_info(current_user: models.User = Depends(get_current_user)):
    
    cancel_at = None
    if current_user.subscription_plan == "pro" and current_user.stripe_customer_id:
        try:
            subscriptions = stripe.Subscription.list(
                customer=current_user.stripe_customer_id, 
                status="all"
            )
            
            for sub in subscriptions.data:
                if sub.status in ["active", "trialing"]:
                    if sub.cancel_at_period_end or sub.cancel_at:
                        cancel_at = sub.cancel_at or sub.current_period_end
                        
                    print(f"DEBUG STRIPE: Sub Status = {sub.status}, Canceled = {bool(cancel_at)}")
                    break
        except Exception as e:
            print(f"Stripe Fetch Error: {e}")

    return {
        "id": current_user.id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "is_verified": current_user.is_verified,
        "is_admin": current_user.email == SUPER_ADMIN_EMAIL,
        "subscription_plan": current_user.subscription_plan,
        "billing_cycle": current_user.billing_cycle,
        "cancel_at": cancel_at,
        "documents_count": current_user.total_uploads or 0,
        "email_notifications": current_user.email_notifications,
        "automated_reminders": getattr(current_user, 'automated_reminders', True)
    }

app.include_router(documents.router)

@app.put("/api/auth/name")
def update_profile(
    data: schemas.ProfileUpdateRequest, 
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_current_user)
):
    current_user.full_name = data.full_name
    db.commit()
    
    return {"message": "Profile updated successfully", "full_name": current_user.full_name}

@app.get("/api/auth/verify")
def verify_email(token: str, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        token_type: str = payload.get("type")

        if token_type != "verify_email":
            return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")

    except Exception:
        # Signature/expiry check failed. We no longer decode the token
        # without verifying it, since an unsigned/forged token could be
        # used to probe whether an arbitrary email is already verified.
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    
    if email is None:
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
        
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    
    if user.is_verified:
        return RedirectResponse(url=f"{FRONTEND_URL}/login.html?already_verified=true")
    
    user.is_verified = True
    db.commit()
    
    return RedirectResponse(url=f"{FRONTEND_URL}/email_success.html")

@app.get("/api/auth/check-status")
@limiter.limit("20/minute")
def check_status(request: Request, email: str, db: Session = Depends(get_db)):
    # SECURITY: this endpoint used to mint and return a live access_token
    # for any email that happened to be verified, with no password check
    # at all -- anyone who knew a user's email could log in as them.
    # It now only ever reports a boolean. The frontend should redirect
    # the user to the normal /login flow once verified=true; it must not
    # expect an access_token from this response anymore.
    user = db.query(models.User).filter(models.User.email == email).first()
    if user and user.is_verified:
        return {"verified": True}
    
    return {"verified": False}

@app.post("/api/auth/forgot-password")
@limiter.limit("3/15minutes")
def forgot_password(request: Request, body: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == body.email).first()
    
    if not user:
        return {"message": "If an account exists, a reset link has been sent."}
    
    user.reset_token_version += 1
    db.commit()
    
    reset_token = create_access_token(
        data={
            "sub": user.email,
            "version": user.reset_token_version,
            "type": "password_reset"
        },
        expires_delta=timedelta(minutes=15)
    )
    
    reset_url = f"{BACKEND_URL}/api/auth/reset-password/verify?token={reset_token}"
    
    print(f"\n--- MOCK EMAIL ---", flush=True)
    print(f"To: {user.email}", flush=True)
    print(f"Subject: Reset your FastSign password", flush=True)
    print(f"Link: {reset_url}", flush=True)
    print(f"------------------\n", flush=True)
    
    return {"message": "If an account exists, a reset link has been sent."}

@app.put("/api/auth/password")
def update_password(
    data: schemas.PasswordUpdateRequest, 
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_current_user)
):
    if not pwd_context.verify(data.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect current password")
    
    if data.current_password == data.new_password:
        raise HTTPException(status_code=400, detail="New password cannot be the same as the current password")
    
    new_pwd = data.new_password
    
    if len(new_pwd) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long")
    if not re.search(r"[A-ZΆΈΉΊΌΎΏΑ-Ω]", new_pwd):
        raise HTTPException(status_code=400, detail="Password must contain at least one uppercase letter")
    if not re.search(r"[0-9]", new_pwd):
        raise HTTPException(status_code=400, detail="Password must contain at least one number")
    if not re.search(r"[^A-Za-z0-9Ά-Ωά-ωάέήίόύώΆΈΉΊΌΎΏ]", new_pwd):
        raise HTTPException(status_code=400, detail="Password must contain at least one special character")

    current_user.hashed_password = pwd_context.hash(new_pwd)
    db.commit()
    
    return {"message": "Password updated successfully"}

@app.post("/api/auth/reset-password")
def reset_password(request: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(request.token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        token_version: int = payload.get("version")
        token_type: str = payload.get("type")
        
        if email is None or token_type != "password_reset":
            raise HTTPException(status_code=400, detail="Invalid token.")
            
    except (JWTError, Exception):
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")

    user = db.query(models.User).filter(models.User.email == email).first()

    if not user or token_version != user.reset_token_version:
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")

    user.hashed_password = hash_password(request.new_password)

    user.reset_token_version += 1
    
    db.commit()

    return {"message": "Password has been reset successfully."}

@app.get("/api/auth/reset-password/verify")
def verify_reset_link(token: str, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        token_version: int = payload.get("version")
        token_type: str = payload.get("type")
        if email is None or token_type != "password_reset":
            return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")

        user = db.query(models.User).filter(models.User.email == email).first()

        if not user or token_version != user.reset_token_version:
            return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
        
    except ExpiredSignatureError:
        return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
        
    except (JWTError, Exception):
        return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
    
    return RedirectResponse(url=f"{FRONTEND_URL}/reset_password.html?token={token}")

@app.post("/api/auth/resend-verification")
@limiter.limit("3/15minutes")
def resend_verification(request: Request, body: schemas.ResendVerificationRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == body.email).first()
    
    if user and not user.is_verified:
        verification_token = create_access_token(
            data={"sub": user.email, "type": "verify_email"},
            expires_delta=timedelta(minutes=30)
        )
        verify_url = f"{BACKEND_URL}/api/auth/verify?token={verification_token}"
        
        print(f"\n--- MOCK EMAIL (RESEND VERIFICATION) ---", flush=True)
        print(f"To: {user.email}", flush=True)
        print(f"Subject: Verify your FastSign account", flush=True)
        print(f"Link: {verify_url}", flush=True)
        print(f"----------------------------------------\n", flush=True)
    
    return {"message": "If an unverified account exists, a new verification link has been sent."}

@app.delete("/api/auth/account")
def delete_user_account(
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_current_user)
):
    if current_user.stripe_customer_id:
        try:
            stripe.Customer.delete(current_user.stripe_customer_id)
            print(f"Stripe Customer {current_user.stripe_customer_id} deleted successfully.")
        except Exception as e:
            print(f"Failed to delete Stripe customer for {current_user.email}: {e}")

    db.query(models.ActivityLog).filter(models.ActivityLog.user_id == current_user.id).update({"user_id": None})

    user_docs = db.query(models.Document).filter(models.Document.owner_id == current_user.id).all()
    for doc in user_docs:
        if doc.file_url and os.path.exists(doc.file_url):
            os.remove(doc.file_url)
        if doc.signed_file_url and os.path.exists(doc.signed_file_url):
            os.remove(doc.signed_file_url)

    user_templates = db.query(models.Template).filter(models.Template.owner_id == current_user.id).all()
    for tpl in user_templates:
        if tpl.file_path and os.path.exists(tpl.file_path):
            os.remove(tpl.file_path)

    db.query(models.Document).filter(models.Document.owner_id == current_user.id).delete()
    db.query(models.Template).filter(models.Template.owner_id == current_user.id).delete()
    
    db.delete(current_user)
    db.commit()
    
    return {"message": "Account, Stripe subscriptions, and all associated documents deleted successfully"}

@app.post("/api/support")
@limiter.limit("3/hour")
async def receive_support_ticket(request: Request,ticket: schemas.SupportTicket):
    telegram_msg = (
        f"🚨 <b>Νέο Support Ticket | FastSign</b>\n\n"
        f"👤 <b>Από:</b> {ticket.email}\n"
        f"🔗 <b>Link:</b> {ticket.doc_link if ticket.doc_link else 'Δεν δόθηκε'}\n\n"
        f"💬 <b>Μήνυμα:</b>\n{ticket.message}"
    )

    telegram_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    async with httpx.AsyncClient() as client:
        response = await client.post(telegram_url, data={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": telegram_msg,
            "parse_mode": "HTML"
        })

    if response.status_code != 200:
        raise HTTPException(status_code=500, detail="Failed to send message.")

    return {"message": "Support ticket sent successfully!"}

@app.get("/api/admin/data")
async def get_admin_data(
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_current_user)
):
    if current_user.email != SUPER_ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Access Forbidden. Admins only.")
    
    users = db.query(models.User).order_by(models.User.id.desc()).all()
    total_users = len(users)
    verified_users = sum(1 for user in users if user.is_verified)
    total_documents = db.query(models.Document).count()

    active_limit = datetime.now(timezone.utc) - timedelta(days=7)
    active_users = sum(1 for user in users if user.last_login and user.last_login >= active_limit)
    
    users_data = []
    for user in users:
        user_docs = db.query(models.Document).filter(models.Document.owner_id == user.id).order_by(models.Document.id.desc()).all()
        
        docs_list = []
        for doc in user_docs:
            docs_list.append({
                "title": doc.title,
                "status": doc.status,
                "signer_email": doc.signer_email,
                "created_at": doc.created_at.isoformat() if doc.created_at else None
            })

        user_templates = db.query(models.Template).filter(models.Template.owner_id == user.id).order_by(models.Template.id.desc()).all()
        
        templates_list = []
        for tpl in user_templates:
            created_str = tpl.created_at.isoformat() if hasattr(tpl.created_at, 'isoformat') else str(tpl.created_at)
            templates_list.append({
                "id": tpl.id,
                "title": tpl.title,
                "created_at": created_str
            })
            
        users_data.append({
            "id": user.id, 
            "email": user.email, 
            "full_name": user.full_name, 
            "is_verified": user.is_verified,
            "documents": docs_list,
            "templates": templates_list
        })
    
    return {
        "stats": {
            "total_users": total_users,
            "verified_users": verified_users,
            "total_documents": total_documents,
            "active_users": active_users
        },
        "users": users_data
    }

@app.put("/api/auth/settings")
async def update_settings(settings: schemas.SettingsUpdate, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if settings.email_notifications is not None:
        current_user.email_notifications = settings.email_notifications
    if settings.automated_reminders is not None:
        current_user.automated_reminders = settings.automated_reminders
    db.commit()
    return {"message": "Settings updated"}

@app.post("/api/stripe/create-checkout-session")
def create_checkout_session(request: schemas.CheckoutRequest, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        if request.interval == "annual":
            price_id = os.getenv("STRIPE_PRICE_ANNUAL")
        else:
            price_id = os.getenv("STRIPE_PRICE_MONTHLY")

        checkout_kwargs = {
            'locale': 'en',
            'billing_address_collection': 'required',
            'tax_id_collection': {'enabled': True},
            'mode': 'subscription',
            'line_items': [{'price': price_id, 'quantity': 1}],
            'success_url': f"{FRONTEND_URL}/thanks.html?session_id={{CHECKOUT_SESSION_ID}}",
            'cancel_url': f"{FRONTEND_URL}/settings.html",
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

@app.post("/api/stripe/create-portal-session")
def create_portal_session(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not current_user.stripe_customer_id:
        raise HTTPException(status_code=400, detail="No active subscription was found.")
        
    try:
        session = stripe.billing_portal.Session.create(
            customer=current_user.stripe_customer_id,
            return_url=f"{FRONTEND_URL}/settings.html",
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

@app.post("/api/stripe/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET")

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, webhook_secret)
    except ValueError as e:
        raise HTTPException(status_code=400, detail="Invalid payload")
    except stripe.error.SignatureVerificationError as e:
        raise HTTPException(status_code=400, detail="Invalid signature")

    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']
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