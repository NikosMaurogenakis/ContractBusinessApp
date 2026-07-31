from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from passlib.context import CryptContext

from app import models, schemas
from app.database import engine, SessionLocal

# Δημιουργία των tables
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="FastSign API")

# Ρύθμιση για την κρυπτογράφηση του κωδικού
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Συνάρτηση που δίνει το session της βάσης δεδομένων
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- ΤΟ ENDPOINT ΤΟΥ REGISTER ---
@app.post("/api/auth/register", response_model=schemas.UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    
    # 1. Ελέγχουμε αν υπάρχει ήδη χρήστης με αυτό το email
    existing_user = db.query(models.User).filter(models.User.email == user.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

    # 2. Κρυπτογραφούμε τον κωδικό (περιορισμός σε 72 bytes για το bcrypt)
    hashed_pwd = pwd_context.hash(user.password[:72])

    # 3. Φτιάχνουμε τον νέο χρήστη (Σημείωση: περνάμε το hashed password, ΟΧΙ το απλό)
    new_user = models.User(
        full_name=user.full_name,
        email=user.email,
        hashed_password=hashed_pwd
    )

    # 4. Αποθηκεύουμε στη βάση
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # 5. Επιστρέφουμε τα στοιχεία του (εκτός του κωδικού)
    return new_user