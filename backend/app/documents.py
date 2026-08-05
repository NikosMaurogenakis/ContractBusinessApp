import os
import uuid
import shutil
from fastapi import APIRouter, Depends, File, UploadFile, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from app.database import get_db
from app.models import Document, User
from app.main import get_current_user
from urllib.parse import quote
from pydantic import BaseModel, EmailStr

# Schema για την αποστολή του email παραλήπτη
class AssignSignerRequest(BaseModel):
    signer_email: EmailStr

class VerifyAccessRequest(BaseModel):
    email: EmailStr

router = APIRouter(prefix="/documents", tags=["Documents"])

# Ορίζουμε το φάκελο που θα σώζονται τα PDFs (μέσα στο container)
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
    # current_user: User = Depends(get_current_user)  <-- Εδώ θα μπει η ταυτοποίηση αργότερα
):
    # 1. Έλεγχος ότι είναι PDF
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Μόνο αρχεία PDF επιτρέπονται.")

    # 2. Δημιουργία ασφαλούς ονόματος αρχείου για να μην έχουμε διπλότυπα
    unique_filename = f"{uuid.uuid4().hex}_{file.filename}"
    file_path = os.path.join(UPLOAD_DIR, unique_filename)

    # 3. Αποθήκευση του αρχείου στο δίσκο (στο φάκελο uploads)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # 4. Δημιουργία του μοναδικού secure token για το link
    secure_token = uuid.uuid4().hex

    # 5. Αποθήκευση εγγραφής στη Βάση Δεδομένων (Πίνακας documents)
    new_document = Document(
        owner_id=current_user.id,  # ⚠️ ΠΡΟΣΩΡΙΝΟ: Βάζουμε hardcoded το ID 1 μέχρι να βάλουμε το Auth
        title=file.filename,
        file_url=file_path,
        secure_token=secure_token,
        status="pending",
        created_at=datetime.now(timezone.utc)
    )
    
    db.add(new_document)
    db.commit()
    db.refresh(new_document)

    # Επιστρέφουμε τα δεδομένα στο Frontend για να δείξει το "File Ready!" και το Link
    return {
        "message": "Το έγγραφο ανέβηκε επιτυχώς!",
        "document_id": new_document.id,
        "secure_token": new_document.secure_token,
        "title": new_document.title,
        "status": new_document.status,
        "created_at": new_document.created_at.isoformat()
    }

# Πρόσθεσε αυτό στο routers/documents.py (ή στο main.py αν τα έχεις όλα εκεί)

@router.get("/recent")
def get_recent_documents(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user) # 👈 ΝΕΟ: Απαιτεί Authentication
):
    recent_docs = (
        db.query(Document)
        .filter(Document.owner_id == current_user.id) # 👈 ΑΛΛΑΓΗ: Φέρνει ΜΟΝΟ τα δικά του
        .order_by(Document.created_at.desc())
        .limit(4)
        .all()
    )
    return recent_docs

@router.get("/all")
def get_all_documents(
    skip: int = 0,
    limit: int = 6, 
    search: str = "",
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    query = db.query(Document).filter(Document.owner_id == current_user.id)
    
    if search:
        # 👈 ΑΛΛΑΓΗ: Χρησιμοποιούμε το icontains αντί για contains
        query = query.filter(Document.title.icontains(search))
        
    total_count = query.count()
    docs = query.order_by(Document.created_at.desc()).offset(skip).limit(limit).all()
    
    return {
        "total": total_count,
        "items": docs
    }

@router.get("/view/{secure_token}")
def view_document(secure_token: str, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    
    if not document or not os.path.exists(document.file_url):
        raise HTTPException(status_code=404, detail="Document not found or deleted.")
        
    # Μετατρέπουμε το όνομα σε ασφαλή μορφή (UTF-8) για τα HTTP Headers
    encoded_title = quote(document.title)
    
    return FileResponse(
        document.file_url, 
        media_type="application/pdf", 
        headers={"Content-Disposition": f"inline; filename*=utf-8''{encoded_title}"}
    )

# 2. Ενημερωμένο /info: Στέλνει αν το έγγραφο απαιτεί email verification
@router.get("/info/{secure_token}")
def get_document_info(secure_token: str, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    owner = db.query(User).filter(User.id == document.owner_id).first()
    
    return {
        "title": document.title,
        "status": document.status,
        "created_at": document.created_at,
        "owner_name": owner.full_name if owner else "Unknown Sender",
        "owner_email": owner.email if owner else "",
        "requires_verification": bool(document.signer_email) # True αν έχει οριστεί email πελάτη
    }

# 1. Endpoint για τον Επιχειρηματία: Κλειδώνει το email του πελάτη στο έγγραφο
@router.post("/set-signer/{secure_token}")
def set_signer_email(
    secure_token: str, 
    data: AssignSignerRequest, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token, 
        Document.owner_id == current_user.id
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
        
    document.signer_email = data.signer_email.lower().strip()
    db.commit()
    
    # --- ΠΡΟΣΟΜΟΙΩΣΗ ΑΠΟΣΤΟΛΗΣ EMAIL ΣΤΟ ΤΕΡΜΑΤΙΚΟ ---
    # Δημιουργούμε το Magic Link που παρακάμπτει τον κωδικό
    magic_link = f"http://localhost:8080/sign.html?token={secure_token}&magic=true"
    
    print(f"\n{'='*60}")
    print(f"📧 [SIMULATED EMAIL] SENT TO: {document.signer_email}")
    print(f"Subject: {current_user.full_name} sent you a document to sign")
    print(f"Link: {magic_link}")
    print(f"{'='*60}\n")
    
    return {"message": "Signer email saved successfully."}

# 3. Endpoint για τον Πελάτη: Ελέγχει αν το email που έβαλε ταιριάζει με το signer_email
@router.post("/verify-access/{secure_token}")
def verify_access(secure_token: str, data: VerifyAccessRequest, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
        
    # Αν δεν έχει οριστεί signer_email, η πρόσβαση είναι ελεύθερη
    if not document.signer_email:
        return {"access_granted": True}
        
    # Έλεγχος αν το email ταιριάζει
    if document.signer_email.lower() == data.email.lower().strip():
        return {"access_granted": True}
    else:
        raise HTTPException(status_code=403, detail="Unauthorized email address.")