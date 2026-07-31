import jwt
from datetime import datetime, timedelta
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from app import models, schemas
from app.database import engine, SessionLocal
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi.responses import RedirectResponse

# Δημιουργία των tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="FastSign API")

# Ρύθμιση για την κρυπτογράφηση του κωδικού
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Ρυθμίσεις για το ψηφιακό εισιτήριο (JWT)
SECRET_KEY = "fastsign_super_secret_key_123" # Σε παραγωγή αυτό το κρύβουμε
ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=7) # Το session λήγει σε 7 μέρες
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
        print(f"Failed to send email: {e}")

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

    verification_token = create_access_token(data={"sub": new_user.email})
    
    # Προσοχή: Εδώ βάζουμε το URL του API που θα δεχτεί το κλικ!
    verify_url = f"http://localhost:8080/api/auth/verify?token={verification_token}"
    
    # Στέλνουμε το πραγματικό email!
    send_real_email(new_user.email, verify_url)

    # Επιστρέφουμε το email στο frontend για να ξέρει ποιον να κάνει polling
    return {"message": "Email sent", "pending_email": new_user.email}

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
        
    return {"full_name": user.full_name, "email": user.email}

# --- ENDPOINT: ΕΠΑΛΗΘΕΥΣΗ EMAIL ---
@app.get("/api/auth/verify")
def verify_email(token: str, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
    except jwt.PyJWTError:
        raise HTTPException(status_code=400, detail="Invalid link")
    
    user = db.query(models.User).filter(models.User.email == email).first()
    if user:
        user.is_verified = True
        db.commit()
    
    # Αντί να επιστρέψει JSON, κάνει ΑΝΑΚΑΤΕΥΘΥΝΣΗ στη σελίδα επιτυχίας!
    return RedirectResponse(url="/email_success.html")

# ΝΕΟ ENDPOINT: Εδώ θα ρωτάει η σελίδα αναμονής κάθε 3 δευτερόλεπτα
@app.get("/api/auth/check-status")
def check_status(email: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == email).first()
    if user and user.is_verified:
        # Αν έγινε verify, του κόβουμε το κανονικό εισιτήριο εισόδου!
        token = create_access_token(data={"sub": user.email})
        return {"verified": True, "access_token": token}
    
    return {"verified": False}