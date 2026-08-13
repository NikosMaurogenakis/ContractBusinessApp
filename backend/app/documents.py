from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Request, Header
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from app.database import get_db
from app.models import Document, User
from app.main import get_current_user, subscribers, notify_user, SECRET_KEY, ALGORITHM
from urllib.parse import quote
from pydantic import BaseModel, EmailStr
from typing import Optional
import fitz, asyncio, json, os, uuid, shutil
from PIL import Image, ImageDraw
from jose import jwt, JWTError
import unicodedata

# Schema για την αποστολή του email παραλήπτη
class AssignSignerRequest(BaseModel):
    signer_email: EmailStr

class VerifyAccessRequest(BaseModel):
    email: EmailStr

router = APIRouter(prefix="/documents", tags=["Documents"])

# Ορίζουμε το φάκελο που θα σώζονται τα PDFs (μέσα στο container)
UPLOAD_DIR = "uploads"
SIGNED_DIR = "signed_documents"

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(SIGNED_DIR, exist_ok=True)

def normalize_text(text: str) -> str:
    if not text:
        return ""
    # 1. Αφαιρεί τόνους/σύμβολα από ΟΛΕΣ τις γλώσσες
    text = ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')
    
    # 2. Μετατροπή σε πεζά
    text = text.lower()
    
    # 3. Το κρατάμε για τα Ελληνικά (εξίσωση του τελικού "ς" με το "σ")
    text = text.replace('ς', 'σ')
    
    return text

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
    await notify_user(current_user.id, {"type": "updated"})

    # Επιστρέφουμε τα δεδομένα στο Frontend για να δείξει το "File Ready!" και το Link
    return {
        "message": "The document was uploaded successfully.",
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

@router.get("/stream")
async def stream_documents(token: str, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    queue = asyncio.Queue()
    subscribers.setdefault(user.id, []).append(queue)

    async def event_generator():
        try:
            while True:
                data = await queue.get()
                yield f"data: {json.dumps(data)}\n\n"
        except asyncio.CancelledError:
            subscribers[user.id].remove(queue)
            raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@router.get("/all")
def get_all_documents(skip: int = 0, limit: int = 6, search: str = "", current_user = Depends(get_current_user), db: Session = Depends(get_db)):
    
    # 1. Φέρνουμε όλα τα έγγραφα του συγκεκριμένου χρήστη
    all_docs = db.query(Document).filter(
        Document.owner_id == current_user.id
    ).order_by(Document.created_at.desc()).all()

    # 2. Αν ο χρήστης έχει γράψει κάτι στην αναζήτηση, κάνουμε το "Έξυπνο Φιλτράρισμα"
    if search:
        normalized_search = normalize_text(search)
        filtered_docs = [
            doc for doc in all_docs
            # Ελέγχουμε αν η κανονικοποιημένη αναζήτηση υπάρχει στον κανονικοποιημένο τίτλο
            if normalized_search in normalize_text(doc.title)
        ]
    else:
        filtered_docs = all_docs

    # 3. Εφαρμόζουμε το Pagination (skip & limit) πάνω στα φιλτραρισμένα αποτελέσματα
    total_docs = len(filtered_docs)
    paginated_docs = filtered_docs[skip : skip + limit]

    return {"total": total_docs, "items": paginated_docs}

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
async def set_signer_email(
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
    
    # 🚀 ΝΕΟ: Στέλνουμε ακαριαίο σήμα στο SSE για να ανανεωθεί το UI την ίδια στιγμή!
    await notify_user(current_user.id, {"type": "updated"})
    
   # Φτιάχνουμε ένα μοναδικό JWT μόνο για αυτό το έγγραφο (Λήγει σε 30 μέρες)
    expire = datetime.now(timezone.utc) + timedelta(days=30)
    magic_token = jwt.encode(
        {"sub": document.signer_email, "doc": secure_token, "exp": expire}, 
        SECRET_KEY, 
        algorithm=ALGORITHM
    )
    
    # Το νέο, αδιαπέραστο link
    magic_link = f"http://localhost:8080/sign.html?token={secure_token}&magic={magic_token}"
    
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

# Schema για το αίτημα υπογραφής
class SignDocumentRequest(BaseModel):
    signature_data: list
    signer_name: Optional[str] = None
    signer_email: Optional[str] = None
    signer_timestamp: Optional[str] = None

# Βοηθητική συνάρτηση: Μετατρέπει τα vector paths σε εικόνα PNG
def vectors_to_image(paths, width=600, height=200):
    img = Image.new("RGBA", (width, height), (255, 255, 255, 0)) # Διαφανές φόντο
    draw = ImageDraw.Draw(img)
    
    for path in paths:
        if len(path) < 2:
            continue
        points = [(pt["x"] * width, pt["y"] * height) for pt in path]
        draw.line(points, fill=(0, 0, 0, 255), width=4)
        
    img_path = "/tmp/temp_signature.png"
    img.save(img_path, "PNG")
    return img_path

def get_unicode_font_path():
    possible_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf"
    ]
    for path in possible_paths:
        if os.path.exists(path):
            return path
    return None

# Endpoint για την ολοκλήρωση της υπογραφής (Burn & Audit Trail)
@router.post("/sign/{secure_token}")
async def sign_document(
    secure_token: str, 
    data: SignDocumentRequest, 
    request: Request,
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
        
    if document.status == "signed":
        raise HTTPException(status_code=400, detail="Document is already signed")

    # 1. Ανίχνευση IP (με υποστήριξη Proxy/Production headers)
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    else:
        client_ip = request.client.host or "Unknown IP"

    # 2. Στοιχεία Υπογράφοντα & Δυναμική Τοπική ώρα
    signer_email = data.signer_email or document.signer_email or "Unknown Email"
    signer_name = data.signer_name or "Authorized Signer"
    
    # Αν το frontend έστειλε τοπική ώρα πελάτη, τη χρησιμοποιούμε. Αλλιώς fallback σε UTC server time.
    if data.signer_timestamp:
        signed_time_display = data.signer_timestamp
    else:
        signed_time_display = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # 3. Μετατροπή Υπογραφής σε Εικόνα PNG
    sig_img_path = vectors_to_image(data.signature_data)

    # 4. Επεξεργασία PDF με PyMuPDF
    pdf_doc = fitz.open(document.file_url)
    page = pdf_doc.new_page(width=595, height=842) # A4
    
    # Πλαίσιο Πιστοποιητικού
    page.draw_rect(fitz.Rect(30, 30, 565, 812), color=(0.9, 0.9, 0.9), width=1)
    
    # --- 🎨 ΝΕΟ: ΛΟΓΟΤΥΠΟ FastSign. ΜΕ ΜΠΛΕ ΤΕΛΕΙΑ ---
    logo_font_size = 22
    logo_text = "FastSign"
    # Υπολογίζουμε το πλάτος της λέξης FastSign για να κολλήσουμε την τελεία ακριβώς δίπλα
    text_width = fitz.get_text_length(logo_text, fontname="hebo", fontsize=logo_font_size)
    
    # Γράφουμε το "FastSign" σε μαύρο Bold
    page.insert_text(fitz.Point(50, 70), logo_text, fontsize=logo_font_size, fontname="hebo", color=(0, 0, 0))
    
    # Γράφουμε την τελεία "." σε Μπλε (#2563EB -> RGB: 37/255, 99/255, 235/255)
    page.insert_text(fitz.Point(50 + text_width, 70), ".", fontsize=logo_font_size, fontname="hebo", color=(37/255, 99/255, 235/255))
    
    # Τίτλος Πιστοποιητικού
    page.insert_text(fitz.Point(50, 100), "DIGITAL SIGNATURE AUDIT TRAIL", fontsize=13, fontname="hebo", color=(0.2, 0.2, 0.2))
    page.draw_line(fitz.Point(50, 115), fitz.Point(545, 115), color=(0.8, 0.8, 0.8), width=1)

    # Μεταδεδομένα (Metadata)
    unicode_font_file = get_unicode_font_path()

    # Μεταδεδομένα (Metadata)
    y = 150
    details = [
        ("Document Title:", document.title),
        ("Document ID:", secure_token),
        ("Signer Name:", signer_name),
        ("Signer Email:", signer_email),
        ("Signed At (Local):", signed_time_display),
        ("IP Address:", client_ip),
        ("Status:", "COMPLETED & LEGALLY BINDING")
    ]
    
    for label, val in details:
        # Τίτλος πεδίου (Bold)
        page.insert_text(fitz.Point(50, y), label, fontsize=10, fontname="hebo", color=(0.3, 0.3, 0.3))
        
        # Τιμή πεδίου με υποστήριξη Unicode (Ελληνικά κ.λπ.)
        if unicode_font_file:
            page.insert_text(
                fitz.Point(170, y), 
                str(val), 
                fontsize=10, 
                fontname="DejaVuSans", 
                fontfile=unicode_font_file, 
                color=(0, 0, 0)
            )
        else:
            page.insert_text(
                fitz.Point(170, y), 
                str(val), 
                fontsize=10, 
                fontname="hebo", 
                color=(0, 0, 0)
            )
        y += 25

    page.draw_line(fitz.Point(50, y + 10), fitz.Point(545, y + 10), color=(0.8, 0.8, 0.8), width=1)
    
    # Εισαγωγή Εικόνας Υπογραφής
    page.insert_text(fitz.Point(50, y + 40), "Digital Signature:", fontsize=11, fontname="hebo")
    sig_rect = fitz.Rect(50, y + 55, 300, y + 155)
    page.insert_image(sig_rect, filename=sig_img_path)
    
    # Νομική Δήλωση στο κάτω μέρος
    page.insert_text(
        fitz.Point(50, 780), 
        "This document was electronically signed via FastSign in compliance with eIDAS & global regulations.", 
        fontsize=8, fontname="hebo", color=(0.5, 0.5, 0.5)
    )

    # 5. Αποθήκευση Υπογεγραμμένου PDF
    signed_filename = f"signed_{document.secure_token}.pdf"

    # Ενώνουμε τον νέο φάκελο SIGNED_DIR με το όνομα του αρχείου
    signed_file_path = os.path.join(SIGNED_DIR, signed_filename)
    pdf_doc.save(signed_file_path)
    pdf_doc.close()
    
    if os.path.exists(sig_img_path):
        os.remove(sig_img_path)

    # 6. Ενημέρωση Βάσης
    document.status = "signed"
    document.signed_file_url = signed_file_path
    document.signer_email = signer_email
    document.signed_at = datetime.now(timezone.utc)
    db.commit()
    await notify_user(document.owner_id, {"type": "updated"})

    # 6. Ενημέρωση Βάσης
    document.status = "signed"
    document.signed_file_url = signed_file_path
    document.signer_email = signer_email
    document.signed_at = datetime.now(timezone.utc)
    db.commit()
    await notify_user(document.owner_id, {"type": "updated"})

    # 🛑 ΝΕΟ: Ειδοποίηση Υπογραφής
    if document.owner and document.owner.email_notifications:
        print(f"\n📧 EMAIL NOTIFICATION: [{signer_email}] signed [{document.title}]\n")

    download_url = f"http://localhost:8000/documents/view-signed/{secure_token}"

    print(f"\n{'='*60}")
    print(f"🎉 [DOCUMENT SIGNED SUCCESS]")
    print(f"📍 Client IP: {client_ip}")
    print(f"🕒 Signed Local Time: {signed_time_display}")
    print(f"🔗 Download Link: {download_url}")
    print(f"{'='*60}\n")

    return {"message": "Document signed successfully!", "download_url": download_url}


# 7. Endpoint για εμφάνιση/λήψη του ΥΠΟΓΕΓΡΑΜΜΕΝΟΥ PDF
@router.get("/view-signed/{secure_token}")
def view_signed_document(secure_token: str, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document or not document.signed_file_url or not os.path.exists(document.signed_file_url):
        raise HTTPException(status_code=404, detail="Signed document not found.")
        
    encoded_title = quote(f"Signed_{document.title}")
    return FileResponse(
        document.signed_file_url, 
        media_type="application/pdf", 
        headers={"Content-Disposition": f"inline; filename*=utf-8''{encoded_title}"}
    )

@router.get("/{secure_token}/status")
def get_document_status(secure_token: str, email: Optional[str] = None, magic: Optional[str] = None, authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()

    document = db.query(Document).filter(Document.secure_token == secure_token).first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found or deleted")

    # 1. Έλεγχος: Είναι ο ιδιοκτήτης αυτός που το ανοίγει;
    is_owner = False
    if authorization and authorization.startswith("Bearer "):
        jwt_token = authorization.split(" ")[1]
        try:
            payload = jwt.decode(jwt_token, SECRET_KEY, algorithms=[ALGORITHM])
            token_email = payload.get("sub")
            if document.owner and document.owner.email == token_email:
                is_owner = True
        except JWTError:
            pass

    # 2. Ειδοποίηση Προβολής (ΜΟΝΟ την πρώτη φορά ΚΑΙ αν ΔΕΝ είναι ο ιδιοκτήτης)
    if not is_owner and not document.is_viewed:
        document.is_viewed = True
        db.commit()
        if document.owner and document.owner.email_notifications:
            client_identifier = document.signer_email if document.signer_email else "An unknown client"
            print(f"\n📧 EMAIL NOTIFICATION: [{client_identifier}] opened [{document.title}]\n")
    
    # 🛑 Ο ΝΕΟΣ ΑΔΙΑΠΕΡΑΣΤΟΣ ΕΛΕΓΧΟΣ ΤΑΥΤΟΠΟΙΗΣΗΣ
    is_verified = False
    if document.signer_email:
        # Αν έβαλε το email του με το χέρι
        if email and document.signer_email.lower().strip() == email.lower().strip():
            is_verified = True
        
        # Αν ήρθε από Magic Link
        elif magic and magic != "true":
            try:
                # 1. Αποκωδικοποιούμε το Token
                payload = jwt.decode(magic, SECRET_KEY, algorithms=[ALGORITHM])
                token_email = payload.get("sub")
                token_doc = payload.get("doc")
                
                # 2. Πρέπει να ταιριάζει ΚΑΙ το email ΚΑΙ το ID του εγγράφου!
                if token_email == document.signer_email and token_doc == secure_token:
                    is_verified = True
            except JWTError:
                # Αν το token είναι ληγμένο, παραποιημένο ή μαντεμένο (π.χ. magic=true), αποτυγχάνει σιωπηλά!
                pass

    sender_name = document.owner.full_name if document.owner else "Secure Sender"
    sender_email = document.owner.email if document.owner else ""

    return {
        "status": document.status,
        "title": document.title,
        "sender_name": sender_name,
        "sender_email": sender_email,
        "signer_email": document.signer_email,
        # Απαιτεί πύλη αν ΔΕΝ ταυτοποιήθηκε (ούτε με email ούτε με magic link)
        "requires_verification": bool(document.signer_email) and not is_verified
    }

# Schema για το Rename
class RenameDocumentRequest(BaseModel):
    new_title: str

# 1. Endpoint: Rename Agreement
@router.put("/{secure_token}/rename")
async def rename_document(
    secure_token: str, 
    data: RenameDocumentRequest, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token, 
        Document.owner_id == current_user.id
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
        
    document.title = data.new_title.strip()
    db.commit()
    await notify_user(current_user.id, {"type": "updated"})
    return {"message": "Document renamed successfully"}

# 2. Endpoint: Delete Agreement
@router.delete("/{secure_token}")
async def delete_document(
    secure_token: str, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token, 
        Document.owner_id == current_user.id
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
        
    # Διαγραφή από τη Βάση (προαιρετικά θα μπορούσες να διαγράψεις και το αρχείο από το δίσκο με os.remove)
    db.delete(document)
    db.commit()
    await notify_user(current_user.id, {"type": "updated"})
    return {"message": "Document deleted successfully"}