from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Depends, HTTPException, status, Request, APIRouter
from fastapi.security import OAuth2PasswordBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from app import models, schemas
from app.database import engine, SessionLocal
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi.responses import RedirectResponse, StreamingResponse
from jose import jwt, JWTError, ExpiredSignatureError
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import asyncio, json, httpx, os, re, smtplib, jwt
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
SUPER_ADMIN_EMAIL = os.getenv("SUPER_ADMIN_EMAIL")

class SupportTicket(BaseModel):
    email: str
    doc_link: str = None
    message: str

class SettingsUpdate(BaseModel):
    email_notifications: bool

# 2. Τα στοιχεία του Telegram (Αντικατάστησε με τα δικά σου)

subscribers: dict[int, list[asyncio.Queue]] = {}

async def notify_user(user_id: int, payload: dict):
    for queue in subscribers.get(user_id, []):
        await queue.put(payload)

# ... 
app = FastAPI(title="FastSign API")

# Δημιουργούμε τον φάκελο αν δεν υπάρχει, για να μην "σκάσει" το mount
os.makedirs("uploads", exist_ok=True)

# Εκθέτουμε τον φάκελο uploads στο URL path "/files"
app.mount("/files", StaticFiles(directory="uploads"), name="uploads")

limiter = Limiter(key_func=get_remote_address)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # Σε παραγωγή θα βάλεις το κανονικό URL π.χ. "http://localhost:8080"
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Δημιουργία των tables
models.Base.metadata.create_all(bind=engine)

# Ρύθμιση για την κρυπτογράφηση του κωδικού
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Ρυθμίσεις για το ψηφιακό εισιτήριο (JWT)
SECRET_KEY = "fastsign_super_secret_key_123" # Σε παραγωγή αυτό το κρύβουμε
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
        # Το default για το Dashboard (7 ημέρες)
        expire = datetime.now(timezone.utc) + timedelta(minutes=1) # Να γινει days=7
        
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# Συνάρτηση που δίνει το session της βάσης δεδομένων
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def send_real_email(receiver_email: str, verify_url: str):
    sender_email = "maurogenakisnikos@gmail.com" # ΒΑΛΕ ΤΟ GMAIL ΣΟΥ ΕΔΩ
    sender_password = "anbe irsa bagb nkum" # ΒΑΛΕ ΤΟ APP PASSWORD ΣΟΥ ΕΔΩ
    
    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Activate your FastSign Account"
    msg["From"] = f"FastSign <{sender_email}>"
    msg["To"] = receiver_email
    
    # Το HTML του Email με το ωραίο μαύρο κουμπί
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

# --- ΤΟ ENDPOINT ΤΟΥ REGISTER ---
@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("100/hour")  # @ Αλλαγη σε 3/hour
def register_user(request: Request, user: schemas.UserCreate, db: Session = Depends(get_db)):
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

    verification_token = create_access_token(
        data={"sub": new_user.email},
        expires_delta=timedelta(minutes=1) # Να γινει 30 αντι για 1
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

# Κάνε import το UserLogin από τα schemas (αν δεν το έχεις ήδη κάνει)
# π.χ. από την αρχή του αρχείου: from .schemas import UserCreate, UserLogin

@app.post("/api/auth/login")
@limiter.limit("5/minute")
def login(
    request: Request,  # 👈 ΑΠΑΡΑΙΤΗΤΟ: Το slowapi χρειάζεται αυτή την παράμετρο!
    user_credentials: schemas.UserLogin, 
    db: Session = Depends(get_db)
):
    # 1. Ψάχνουμε τον χρήστη με βάση το email
    user = db.query(models.User).filter(models.User.email == user_credentials.email).first()
    
    # 2. Ελέγχουμε αν υπάρχει και αν ο κωδικός είναι σωστός
    if not user or not verify_password(user_credentials.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
        
    # 3. ΕΛΕΓΧΟΣ: Έχει επιβεβαιώσει το email του;
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email to log in. Check your inbox.")
        
    # 4. Δημιουργούμε το Token
    access_token = create_access_token(data={"sub": user.email})

    user.last_login = datetime.now(timezone.utc)
    db.commit()
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "full_name": user.full_name
    }

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        # Αποκρυπτογραφούμε το εισιτήριο
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except (JWTError, Exception):
        raise credentials_exception
        
    # Βρίσκουμε τον χρήστη στη βάση
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
        
    # Μπλοκάρουμε όσους δεν έχουν κάνει verify!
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
        "email_notifications": current_user.email_notifications
    }

# --- ENDPOINT: ΕΠΑΛΗΘΕΥΣΗ EMAIL ---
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
        # Το token έληξε! Ας δούμε όμως ποιανού ήταν, παρακάμπτοντας τον έλεγχο λήξης
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_signature": False, "verify_exp": False})
            email = payload.get("sub")
            if email:
                user = db.query(models.User).filter(models.User.email == email).first()
                # Αν ο χρήστης είναι ΗΔΗ verified, τον στέλνουμε στο login με ειδικό μήνυμα!
                if user and user.is_verified:
                    return RedirectResponse(url=f"{FRONTEND_URL}/login.html?already_verified=true")
        except Exception:
            pass
            
        # Αν δεν ήταν verified και απλά έληξε, πάει στο error page
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    
    if email is None:
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
        
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    
    if user.is_verified:
        return RedirectResponse(url=f"{FRONTEND_URL}/login.html?already_verified=true")
    
    # Διαφορετικά, τον κάνουμε Verify τώρα!
    user.is_verified = True
    db.commit()
    
    return RedirectResponse(url=f"{FRONTEND_URL}/email_success.html")

# ΝΕΟ ENDPOINT: Εδώ θα ρωτάει η σελίδα αναμονής κάθε 3 δευτερόλεπτα
@app.get("/api/auth/check-status")
def check_status(email: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == email).first()
    if user and user.is_verified:
        # Αν έγινε verify, του κόβουμε το κανονικό εισιτήριο εισόδου!
        token = create_access_token(data={"sub": user.email})
        return {"verified": True, "access_token": token}
    
    return {"verified": False}

# (Σιγουρέψου ότι έχεις κάνει import το ForgotPasswordRequest: from .schemas import UserCreate, UserLogin, ForgotPasswordRequest)

@app.post("/api/auth/forgot-password")
@limiter.limit("3/15minutes")
def forgot_password(request: Request, body: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == body.email).first()
    
    # ΠΑΝΤΑ επιστρέφουμε 200 OK, ακόμα κι αν δεν βρεθεί ο χρήστης
    if not user:
        return {"message": "If an account exists, a reset link has been sent."}
    
    # Δημιουργούμε Token 15 λεπτών (Security Standard)
    # 1. Αυξάνουμε το version, άρα ΑΚΥΡΩΝΟΥΜΕ τα παλιά links ακαριαία!
    user.reset_token_version += 1
    db.commit()
    
    # 2. Φτιάχνουμε το νέο Token (Βάζουμε το version μέσα!)
    reset_token = create_access_token(
        data={
            "sub": user.email,
            "version": user.reset_token_version # 🛑 ΝΕΟ
        },
        expires_delta=timedelta(minutes=1)
    )
    
    # Φτιάχνουμε το Link (αργότερα θα βάλουμε το κανονικό domain σου)
    reset_url = f"http://localhost:8000/api/auth/reset-password/verify?token={reset_token}"
    
    # Στέλνουμε το Email (Τώρα το τυπώνουμε στο τερματικό για ευκολία στο Development)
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
    # Α. Έλεγχος αν ο παλιός κωδικός είναι σωστός
    if not pwd_context.verify(data.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect current password")
    
    # Β. ΝΕΟ: Έλεγχος αν ο νέος κωδικός είναι ίδιος με τον παλιό
    if data.current_password == data.new_password:
        raise HTTPException(status_code=400, detail="New password cannot be the same as the current password")
    
    # Γ. Αυστηρός έλεγχος του νέου κωδικού (Backend Validation)
    new_pwd = data.new_password
    
    if len(new_pwd) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters long")
    if not re.search(r"[A-ZΆΈΉΊΌΎΏΑ-Ω]", new_pwd):
        raise HTTPException(status_code=400, detail="Password must contain at least one uppercase letter")
    if not re.search(r"[0-9]", new_pwd):
        raise HTTPException(status_code=400, detail="Password must contain at least one number")
    if not re.search(r"[^A-Za-z0-9Ά-Ωά-ωάέήίόύώΆΈΉΊΌΎΏ]", new_pwd):
        raise HTTPException(status_code=400, detail="Password must contain at least one special character")

    # Δ. Αποθήκευση του νέου κωδικού
    current_user.hashed_password = pwd_context.hash(new_pwd)
    db.commit()
    
    return {"message": "Password updated successfully"}

@app.post("/api/auth/reset-password")
def reset_password(request: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    try:
        # 1. Αποκωδικοποιούμε το Token για να δούμε σε ποιο email ανήκει
        payload = jwt.decode(request.token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        token_version: int = payload.get("version")
        
        if email is None:
            raise HTTPException(status_code=400, detail="Invalid token.")
            
    except (JWTError, Exception):
        # Αν το token έληξε (πέρασαν τα 15 λεπτά) ή είναι παραποιημένο
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")

    # 2. Βρίσκουμε τον χρήστη
    user = db.query(models.User).filter(models.User.email == email).first()

    if not user or token_version != user.reset_token_version:
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")

    # 3. Κρυπτογραφούμε τον ΝΕΟ κωδικό και τον αποθηκεύουμε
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
        token_version: int = payload.get("version") # 🛑 ΝΕΟ
        if email is None:
            return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")

        user = db.query(models.User).filter(models.User.email == email).first()

        if not user or token_version != user.reset_token_version:
            return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
        
    except ExpiredSignatureError:
        # 🛑 Το token έληξε (πέρασε το 1 λεπτό / 15 λεπτά)
        return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
        
    except (JWTError, Exception):
        # 🛑 Το token είναι άκυρο, κομμένο ή παραποιημένο
        return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
    
    # Αν όλα είναι ΟΚ, πάμε για αλλαγή κωδικού
    return RedirectResponse(url=f"{FRONTEND_URL}/reset_password.html?token={token}")

@app.post("/api/auth/resend-verification")
@limiter.limit("3/15minutes") # 🛑 ΝΕΟ: Το όριο για το spam!
def resend_verification(request: Request, body: schemas.ResendVerificationRequest, db: Session = Depends(get_db)):
    # 🛑 ΠΡΟΣΟΧΗ: Αλλάξαμε το request.email σε body.email γιατί προσθέσαμε το Request object για τον limiter!
    user = db.query(models.User).filter(models.User.email == body.email).first()
    
    if user and not user.is_verified:
        # Δημιουργούμε νέο Token 30 λεπτών
        verification_token = create_access_token(
            data={"sub": user.email},
            expires_delta=timedelta(minutes=1) # Θα γίνει 30 αντί για 1
        )
        verify_url = f"http://localhost:8000/api/auth/verify?token={verification_token}"
        
        print(f"\n--- MOCK EMAIL (RESEND VERIFICATION) ---", flush=True)
        print(f"To: {user.email}", flush=True)
        print(f"Subject: Verify your FastSign account", flush=True)
        print(f"Link: {verify_url}", flush=True)
        print(f"----------------------------------------\n", flush=True)
    
    # Επιστρέφουμε πάντα επιτυχία για λόγους ασφαλείας
    return {"message": "If an unverified account exists, a new verification link has been sent."}

@app.delete("/api/auth/account")
def delete_user_account(
    db: Session = Depends(get_db), 
    current_user: models.User = Depends(get_current_user)
):
    # 1. Διαγραφή όλων των εγγράφων του χρήστη βάσει του owner_id
    # (Σημείωση: Αν στο models.py έχεις ονομάσει τη στήλη 'user_id' αντί για 'owner_id', άλλαξέ το αντίστοιχα παρακάτω)
    db.query(models.Document).filter(models.Document.owner_id == current_user.id).delete()
    
    # 2. Διαγραφή του ίδιου του λογαριασμού
    db.delete(current_user)
    db.commit()
    
    return {"message": "Account and all associated documents deleted successfully"}

@app.post("/api/support")
@limiter.limit("3/hour")
async def receive_support_ticket(request: Request,ticket: SupportTicket):
    # Φτιάχνουμε το μήνυμα με ωραία μορφοποίηση (emojis)
    telegram_msg = (
        f"🚨 <b>Νέο Support Ticket | FastSign</b>\n\n"
        f"👤 <b>Από:</b> {ticket.email}\n"
        f"🔗 <b>Link:</b> {ticket.doc_link if ticket.doc_link else 'Δεν δόθηκε'}\n\n"
        f"💬 <b>Μήνυμα:</b>\n{ticket.message}"
    )

    telegram_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    
    # Στέλνουμε το μήνυμα στο Telegram μέσω HTTP Request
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
    # 1. Security Check
    if current_user.email != SUPER_ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Access Forbidden. Admins only.")
    
    users = db.query(models.User).order_by(models.User.id.desc()).all()
    total_users = len(users)
    verified_users = sum(1 for user in users if user.is_verified)
    total_documents = db.query(models.Document).count()

    active_limit = datetime.now(timezone.utc) - timedelta(days=7)
    active_users = sum(1 for user in users if user.last_login and user.last_login >= active_limit)
    
    # 2. Προετοιμασία λίστας χρηστών ΜΑΖΙ με τα έγγραφά τους
    users_data = []
    for user in users:
        # Φέρνουμε τα έγγραφα του συγκεκριμένου χρήστη
        user_docs = db.query(models.Document).filter(models.Document.owner_id == user.id).order_by(models.Document.id.desc()).all()
        
        docs_list = []
        for doc in user_docs:
            docs_list.append({
                "title": doc.title,
                "status": doc.status,
                "signer_email": doc.signer_email,
                "created_at": doc.created_at.isoformat() if doc.created_at else None
            })
            
        users_data.append({
            "id": user.id, 
            "email": user.email, 
            "full_name": user.full_name, 
            "is_verified": user.is_verified,
            "documents": docs_list # 🚀 Προσθέσαμε τον φάκελο με τα έγγραφα εδώ!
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
async def update_settings(settings: SettingsUpdate, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    current_user.email_notifications = settings.email_notifications
    db.commit()
    return {"message": "Settings updated"}