from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Depends, HTTPException, status, Request, APIRouter, Response
from fastapi.security import OAuth2PasswordBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from app import models, schemas
from app.database import engine, SessionLocal
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi.responses import RedirectResponse, StreamingResponse, JSONResponse
from jose import jwt, JWTError, ExpiredSignatureError
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import asyncio, json, httpx, os, re, smtplib, jwt, stripe, math
from pydantic import BaseModel
from dotenv import load_dotenv
from disposable_email_domains import blocklist

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
SUPER_ADMIN_EMAIL = os.getenv("SUPER_ADMIN_EMAIL")
FRONTEND_URL = os.getenv("FRONTEND_URL")
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")

class SupportTicket(BaseModel):
    email: str
    doc_link: str = None
    message: str

class CheckoutRequest(BaseModel):
    interval: str

subscribers: dict[int, list[asyncio.Queue]] = {}

async def notify_user(user_id: int, payload: dict):
    for queue in subscribers.get(user_id, []):
        await queue.put(payload)

app = FastAPI(title="FastSign API")

os.makedirs("uploads", exist_ok=True)

limiter = Limiter(key_func=get_remote_address)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8080", "http://172.21.0.1:8080"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "You've reached our hourly safety limit to prevent spam. Please try again in an hour, or contact support if you need high-volume automated sending."}
    )

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)

models.Base.metadata.create_all(bind=engine)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

SECRET_KEY = "fastsign_super_secret_key_123"
ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(days=7)
        
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def send_real_email(receiver_email: str, verify_url: str):
    sender_email = "maurogenakisnikos@gmail.com"
    sender_password = "anbe irsa bagb nkum"
    
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Activate your FastSign Account"
    msg["From"] = f"FastSign <{sender_email}>"
    msg["To"] = receiver_email
    
    html = f"""
    <html>
        <body style="font-family: Arial, sans-serif; text-align: center; padding: 40px; background-color: #f5f2eb;">
            <div style="max-w-md; margin: auto; background: white; padding: 30px; border-radius: 16px; border: 1px solid #e8e4d9;">
                <h1 style="color: #1a1a1a;">Welcome to FastSign.</h1>
                <p style="color: #5c5952; margin-bottom: 30px;">Click the button below to securely activate your account.</p>
                <a href="{verify_url}" style="display: inline-block; padding: 14px 28px; background-color: #000; color: #fff; text-decoration: none; border-radius: 8px; font-weight: bold;">Activate Account</a>
            </div>
        </body>
    </html>
    """
    msg.attach(MIMEText(html, "html"))
    
    try:
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465)
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, receiver_email, msg.as_string())
        server.quit()
    except Exception as e:
        print(f"Failed to send email: {e}", flush=True)

def send_reminder_email(receiver_email: str, doc_title: str, secure_token: str):
    print(f"\n--- MOCK EMAIL (REMINDER) ---", flush=True)
    print(f"To: {receiver_email}", flush=True)
    print(f"Subject: Action Required: Please sign {doc_title}", flush=True)
    print(f"Link: {FRONTEND_URL}/sign.html?token={secure_token}", flush=True)
    print(f"-----------------------------\n", flush=True)

def send_reminder_email_real(receiver_email: str, doc_title: str, secure_token: str):
    sender_email = "maurogenakisnikos@gmail.com"
    sender_password = "anbe irsa bagb nkum"
    
    sign_url = f"{FRONTEND_URL}/sign.html?token={secure_token}"
    
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Action Required: Please sign {doc_title}"
    msg["From"] = f"FastSign Reminder <{sender_email}>"
    msg["To"] = receiver_email
    
    html = f"""
    <html>
        <body style="font-family: Arial, sans-serif; text-align: center; padding: 40px; background-color: #f5f2eb;">
            <div style="max-w-md; margin: auto; background: white; padding: 30px; border-radius: 16px; border: 1px solid #e8e4d9;">
                <h1 style="color: #1a1a1a;">Signature Reminder</h1>
                <p style="color: #5c5952; margin-bottom: 30px;">
                    This is a gentle reminder that the document <b>"{doc_title}"</b> is still waiting for your signature.
                </p>
                <a href="{sign_url}" style="display: inline-block; padding: 14px 28px; background-color: #000; color: #fff; text-decoration: none; border-radius: 8px; font-weight: bold;">Review & Sign Now</a>
            </div>
        </body>
    </html>
    """
    msg.attach(MIMEText(html, "html"))
    
    try:
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465)
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, receiver_email, msg.as_string())
        server.quit()
        print(f"Reminder email sent to {receiver_email} for '{doc_title}'")
    except Exception as e:
        print(f"Failed to send reminder email: {e}")

async def check_for_reminders():
    while True:
        try:
            db = SessionLocal()
            
            one_min_ago = datetime.now(timezone.utc) - timedelta(minutes=1) # Θα γινει days=3
            two_mins_ago = datetime.now(timezone.utc) - timedelta(minutes=2) # Θα γινει days=4
            
            pending_docs = db.query(models.Document).join(models.User).filter(
                models.Document.status == "pending",
                models.Document.signer_email.isnot(None),
                models.Document.email_sent_at.isnot(None),
                models.Document.reminder_sent == False,
                models.Document.email_sent_at <= one_min_ago, # Θα γινει models.Document.email_sent_at <= three_days_ago,
                models.Document.email_sent_at >= two_mins_ago, # Θα γινει models.Document.email_sent_at >= four_days_ago,
                models.User.automated_reminders == True
            ).all()

            for doc in pending_docs:
                send_reminder_email(doc.signer_email, doc.title, doc.secure_token)
                doc.reminder_sent = True
                db.commit()
                
                await notify_user(doc.owner_id, {"type": "updated"})
                
            db.close()
        except Exception as e:
            print(f"Error in background reminder task: {e}")
            
        await asyncio.sleep(10)

async def check_for_reminders_real():
    while True:
        try:
            db = SessionLocal()
            three_days_ago = datetime.now(timezone.utc) - timedelta(days=3)
            
            pending_docs = db.query(models.Document).filter(
                models.Document.status == "pending",
                models.Document.signer_email.isnot(None),
                models.Document.reminder_sent == False,
                models.Document.created_at <= three_days_ago
            ).all()

            for doc in pending_docs:
                send_reminder_email(doc.signer_email, doc.title, doc.secure_token)
                doc.reminder_sent = True
                db.commit()
                
            db.close()
        except Exception as e:
            print(f"Error in background reminder task: {e}")
            
        await asyncio.sleep(86400) 

@app.on_event("startup")
async def startup_event_real():
    asyncio.create_task(check_for_reminders())
    print("Background reminder task started!")

@app.on_event("startup")
async def startup_event():
    asyncio.create_task(check_for_reminders())
    print("Background reminder task started (Testing Mode: 1 min)!")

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
        data={"sub": new_user.email},
        expires_delta=timedelta(minutes=30)
    )

    verify_url = f"http://localhost:8000/api/auth/verify?token={verification_token}"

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
        
    access_token = create_access_token(data={"sub": user.email})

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
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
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

def get_current_user(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("fastsign_token")
    
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except (JWTError, Exception):
        raise HTTPException(status_code=401, detail="Could not validate credentials")
        
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
        
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified")
        
    return user

@app.get("/api/auth/me")
def get_current_user_info(current_user: models.User = Depends(get_current_user)):

    return {
        "id": current_user.id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "is_verified": current_user.is_verified,
        "is_admin": current_user.email == SUPER_ADMIN_EMAIL,
        "subscription_plan": current_user.subscription_plan,
        "documents_count": current_user.total_uploads or 0,
        "email_notifications": current_user.email_notifications,
        "automated_reminders": getattr(current_user, 'automated_reminders', True)
    }

from app import documents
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
    FRONTEND_URL = "http://localhost:8080"
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        
    except Exception:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_signature": False, "verify_exp": False})
            email = payload.get("sub")
            if email:
                user = db.query(models.User).filter(models.User.email == email).first()
                if user and user.is_verified:
                    return RedirectResponse(url=f"{FRONTEND_URL}/login.html?already_verified=true")
        except Exception:
            pass
            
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
def check_status(email: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == email).first()
    if user and user.is_verified:
        token = create_access_token(data={"sub": user.email})
        return {"verified": True, "access_token": token}
    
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
            "version": user.reset_token_version
        },
        expires_delta=timedelta(minutes=15)
    )
    
    reset_url = f"http://localhost:8000/api/auth/reset-password/verify?token={reset_token}"
    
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
        
        if email is None:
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
    FRONTEND_URL = "http://localhost:8080"
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        token_version: int = payload.get("version")
        if email is None:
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
            data={"sub": user.email},
            expires_delta=timedelta(minutes=30)
        )
        verify_url = f"http://localhost:8000/api/auth/verify?token={verification_token}"
        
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

    db.query(models.Document).filter(models.Document.owner_id == current_user.id).delete()
    
    db.delete(current_user)
    db.commit()
    
    return {"message": "Account, Stripe subscriptions, and all associated documents deleted successfully"}

@app.post("/api/support")
@limiter.limit("3/hour")
async def receive_support_ticket(request: Request,ticket: SupportTicket):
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
def create_checkout_session(request: CheckoutRequest, current_user: models.User = Depends(get_current_user)):
    try:
        if request.interval == "annual":
            price_id = os.getenv("STRIPE_PRICE_ANNUAL")
        else:
            price_id = os.getenv("STRIPE_PRICE_MONTHLY")

        checkout_kwargs = {
            'payment_method_types': ['card'],
            'mode': 'subscription',
            'customer_email': current_user.email,
            'line_items': [{'price': price_id, 'quantity': 1}],
            'success_url': f"{FRONTEND_URL}/dashboard.html?session_id={{CHECKOUT_SESSION_ID}}",
            'cancel_url': f"{FRONTEND_URL}/settings.html",
            'client_reference_id': str(current_user.id)
        }

        session = stripe.checkout.Session.create(**checkout_kwargs)
        
        return {"url": session.url}

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/stripe/create-portal-session")
def create_portal_session(current_user: models.User = Depends(get_current_user)):
    if not current_user.stripe_customer_id:
        raise HTTPException(status_code=400, detail="No active subscription was found.")
        
    session = stripe.billing_portal.Session.create(
        customer=current_user.stripe_customer_id,
        return_url=f"{FRONTEND_URL}/settings.html"
    )
    return {"url": session.url}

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
        
        user = db.query(models.User).filter(models.User.id == int(user_id)).first()
        if user:
            user.stripe_customer_id = stripe_customer_id
            user.subscription_plan = "pro"
            db.commit()
            print(f"The user {user.email} has been upgraded to PRO!")

    return {"status": "success"}