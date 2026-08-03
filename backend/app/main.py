import jwt
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from app import models, schemas
from app.database import engine, SessionLocal
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi.responses import RedirectResponse
from passlib.context import CryptContext
from jose import jwt, JWTError
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import os

# ... 
app = FastAPI(title="FastSign API")

# Δημιουργούμε τον φάκελο αν δεν υπάρχει, για να μην "σκάσει" το mount
os.makedirs("uploads", exist_ok=True)

# Εκθέτουμε τον φάκελο uploads στο URL path "/files"
app.mount("/files", StaticFiles(directory="uploads"), name="uploads")

limiter = Limiter(key_func=get_remote_address)
app = FastAPI(title="FastSign API")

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
        expire = datetime.now(timezone.utc) + timedelta(days=7)
        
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
def register_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    existing_user = db.query(models.User).filter(models.User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    hashed_pwd = pwd_context.hash(user.password[:72])

    new_user = models.User(
        full_name=user.full_name,
        email=user.email,
        hashed_password=hashed_pwd
    )

    # Αποθηκεύουμε τον χρήστη στη βάση (is_verified = False)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # Φτιάχνουμε το ειδικό Token επαλήθευσης (Λήγει αυστηρά σε 30 λεπτά!)
    verification_token = create_access_token(
        data={"sub": new_user.email},
        expires_delta=timedelta(minutes=1) # ΕΔΩ ΘΑ ΓΙΝΕΙ 30
    )

    # Φτιάχνουμε το Link ενεργοποίησης (Αυτό το endpoint θα το φτιάξουμε σε λίγο αν δεν το έχουμε)
    verify_url = f"http://localhost:8000/api/auth/verify?token={verification_token}"

    # --- MOCK EMAIL (VERIFICATION) ---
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
def login(user_credentials: schemas.UserLogin, db: Session = Depends(get_db)):
    # 1. Ψάχνουμε τον χρήστη με βάση το email
    user = db.query(models.User).filter(models.User.email == user_credentials.email).first()
    
    # 2. Ελέγχουμε αν υπάρχει και αν ο κωδικός είναι σωστός
    # (Προσοχή: Υποθέτω ότι έχεις μια συνάρτηση verify_password(plain, hashed) στο utils σου)
    if not user or not verify_password(user_credentials.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
        
    # 3. Δημιουργούμε το Token (ΧΩΡΙΣ expires_delta, άρα θα πάρει τις 7 ημέρες από default!)
    access_token = create_access_token(data={"sub": user.email})
    
    # 4. Επιστρέφουμε το Token ΚΑΙ το full_name (για το Optimistic UI του Dashboard)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "full_name": user.full_name
    }

# --- ENDPOINT: ΠΟΙΟΣ ΕΙΜΑΙ; ---
@app.get("/api/auth/me")
def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    try:
        # Αποκρυπτογραφούμε το εισιτήριο
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
        
    # Βρίσκουμε τον χρήστη στη βάση
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
        
    # Μπλοκάρουμε όσους δεν έχουν κάνει verify!
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified")
        
    return user

# --- ENDPOINT: ΕΠΑΛΗΘΕΥΣΗ EMAIL ---
from app import documents
app.include_router(documents.router)

@app.get("/api/auth/verify")
def verify_email(token: str, db: Session = Depends(get_db)):
    FRONTEND_URL = "http://localhost:8080"
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    except JWTError:
        # Αν το token έληξε, τον στέλνουμε στη σελίδα σφάλματος HTML!
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        return RedirectResponse(url=f"{FRONTEND_URL}/email_error.html")
    
    if not user.is_verified:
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
    reset_token = create_access_token(
        data={"sub": user.email},
        expires_delta=timedelta(minutes=1) # ΕΔΩ ΘΑ ΓΙΝΕΙ 15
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

@app.post("/api/auth/reset-password")
def reset_password(request: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    try:
        # 1. Αποκωδικοποιούμε το Token για να δούμε σε ποιο email ανήκει
        payload = jwt.decode(request.token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        
        if email is None:
            raise HTTPException(status_code=400, detail="Invalid token.")
            
    except JWTError:
        # Αν το token έληξε (πέρασαν τα 15 λεπτά) ή είναι παραποιημένο
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")

    # 2. Βρίσκουμε τον χρήστη
    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    # 3. Κρυπτογραφούμε τον ΝΕΟ κωδικό και τον αποθηκεύουμε
    user.hashed_password = hash_password(request.new_password)
    db.commit()

    return {"message": "Password has been reset successfully."}

@app.get("/api/auth/reset-password/verify")
def verify_reset_link(token: str):
    FRONTEND_URL = "http://localhost:8080"
    
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            # Λάθος token -> Πίσω στο forgot_password
            return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
    except JWTError:
        # Έληξε το token (πέρασαν 15 λεπτά) -> Πίσω στο forgot_password!
        return RedirectResponse(url=f"{FRONTEND_URL}/forgot_password.html?expired=true")
    
    # Αν όλα είναι ΟΚ, πάμε για αλλαγή κωδικού
    return RedirectResponse(url=f"{FRONTEND_URL}/reset_password.html?token={token}")

@app.post("/api/auth/resend-verification")
def resend_verification(request: schemas.ResendVerificationRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == request.email).first()
    
    if user and not user.is_verified:
        # Δημιουργούμε νέο Token 30 λεπτών
        verification_token = create_access_token(
            data={"sub": user.email},
            expires_delta=timedelta(minutes=1) # ΕΔΩ ΘΑ ΓΙΝΕΙ 30
        )
        verify_url = f"http://localhost:8000/api/auth/verify?token={verification_token}"
        
        print(f"\n--- MOCK EMAIL (RESEND VERIFICATION) ---", flush=True)
        print(f"To: {user.email}", flush=True)
        print(f"Subject: Verify your FastSign account", flush=True)
        print(f"Link: {verify_url}", flush=True)
        print(f"----------------------------------------\n", flush=True)
    
    # Επιστρέφουμε πάντα επιτυχία για λόγους ασφαλείας
    return {"message": "If an unverified account exists, a new verification link has been sent."}