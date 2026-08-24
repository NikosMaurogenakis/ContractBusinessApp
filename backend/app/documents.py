from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Request, Header, Query, Form
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from app.models import Document, User, Template, ActivityLog
from app.main import get_current_user, subscribers, notify_user, SECRET_KEY, ALGORITHM, limiter, get_db
from urllib.parse import quote
from pydantic import BaseModel, EmailStr
from typing import Optional
import pymupdf as fitz
import asyncio, json, os, uuid, shutil, unicodedata
from PIL import Image, ImageDraw
from jose import jwt, JWTError
from pyhanko.sign import signers
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from dotenv import load_dotenv

load_dotenv()

class AssignSignerRequest(BaseModel):
    signer_email: EmailStr

class VerifyAccessRequest(BaseModel):
    email: EmailStr

class UseTemplateRequest(BaseModel):
    signer_email: Optional[EmailStr] = None

router = APIRouter(prefix="/documents", tags=["Documents"])

UPLOAD_DIR = "uploads"
SIGNED_DIR = "signed_documents"
TEMPLATE_DIR = "templates_storage"
FRONTEND_URL = os.getenv("FRONTEND_URL")

os.makedirs(TEMPLATE_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(SIGNED_DIR, exist_ok=True)

def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')
    
    text = text.lower()
    
    text = text.replace('ς', 'σ')
    
    return text

@router.post("/upload")
@limiter.limit("100/hour")
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    signer_email: Optional[str] = Form(None),
    is_template: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    if current_user.subscription_plan != "pro" and current_user.total_uploads >= 5:
        raise HTTPException(
            status_code=403, 
            detail="You have reached the limit of 5 free documents. Please upgrade to Pro for unlimited access."
        )
    
    if file.content_type != "application/pdf" and not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    file_bytes = await file.read()

    if len(file_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File size exceeds the 5MB limit.")

    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Security Alert: Invalid PDF signature (Magic bytes mismatch).")

    try:
        pdf_check = fitz.open(stream=file_bytes, filetype="pdf")
        pdf_check.close()
    except Exception:
        raise HTTPException(status_code=400, detail="Security Alert: Corrupted or disguised file detected.")

    filename = f"{uuid.uuid4()}_{file.filename}"
    file_path = os.path.join(UPLOAD_DIR, filename)

    with open(file_path, "wb") as buffer:
        buffer.write(file_bytes)

    title = os.path.splitext(file.filename)[0]
    secure_token = str(uuid.uuid4())

    new_doc = Document(
        title=title,
        file_url=file_path,
        secure_token=secure_token,
        signer_email=signer_email,
        owner_id=current_user.id
    )
    db.add(new_doc)
    
    saved_as_template = False
    if is_template and is_template.lower() in ["true", "1", "yes"]:
        template_filename = f"{uuid.uuid4()}_{file.filename}"
        template_path = os.path.join(TEMPLATE_DIR, template_filename)
        shutil.copyfile(file_path, template_path)
        
        new_template = Template(
            title=title,
            file_path=template_path,
            owner_id=current_user.id
        )
        db.add(new_template)
        saved_as_template = True

    client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if request.headers.get("x-forwarded-for") else request.client.host
    new_log = ActivityLog(user_id=current_user.id, action="UPLOAD", details=f"Uploaded file: {title}", ip_address=client_ip)
    db.add(new_log)

    current_user.total_uploads = (current_user.total_uploads or 0) + 1
    db.commit()
    db.refresh(new_doc)

    await notify_user(current_user.id, {"type": "created"})

    return {
        "message": "Document uploaded successfully",
        "secure_token": secure_token,
        "title": new_doc.title,
        "is_template": saved_as_template
    }


@router.get("/recent")
def get_recent_documents(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    recent_docs = (
        db.query(Document)
        .filter(Document.owner_id == current_user.id)
        .order_by(Document.created_at.desc())
        .limit(4)
        .all()
    )
    return recent_docs

@router.get("/stream")
async def stream_documents(request: Request, db: Session = Depends(get_db)):

    token = request.cookies.get("fastsign_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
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
    
    all_docs = db.query(Document).filter(
        Document.owner_id == current_user.id
    ).order_by(Document.created_at.desc()).all()

    if search:
        normalized_search = normalize_text(search)
        filtered_docs = [
            doc for doc in all_docs
            if normalized_search in normalize_text(doc.title)
        ]
    else:
        filtered_docs = all_docs

    total_docs = len(filtered_docs)
    paginated_docs = filtered_docs[skip : skip + limit]

    return {"total": total_docs, "items": paginated_docs}

@router.get("/view/{secure_token}")
def view_document(
    secure_token: str, 
    request: Request,
    magic: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document or not os.path.exists(document.file_url):
        raise HTTPException(status_code=404, detail="Document not found or deleted.")

    is_authorized = False
    if not document.signer_email:
        is_authorized = True
        
    token = request.cookies.get("fastsign_token")
    if token:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            if document.owner and document.owner.email == payload.get("sub"):
                is_authorized = True
        except JWTError:
            pass
            
    if magic and document.signer_email:
        try:
            payload = jwt.decode(magic, SECRET_KEY, algorithms=[ALGORITHM])
            if payload.get("sub") == document.signer_email and payload.get("doc") == secure_token:
                is_authorized = True
        except JWTError:
            pass

    if not is_authorized:
        raise HTTPException(status_code=403, detail="Access Denied. You are not authorized to view this document.")

    encoded_title = quote(f"{document.title}.pdf")
    return FileResponse(
        document.file_url, 
        media_type="application/pdf", 
        headers={"Content-Disposition": f"inline; filename*=utf-8''{encoded_title}"}
    )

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
        "requires_verification": bool(document.signer_email)
    }

@router.post("/set-signer/{secure_token}")
async def set_signer_email(
    request: Request,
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

    client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if request.headers.get("x-forwarded-for") else request.client.host
    new_log = ActivityLog(user_id=current_user.id, action="SEND_EMAIL", details=f"Sent document '{document.title}' to {data.signer_email.lower().strip()}", ip_address=client_ip)
    db.add(new_log)

    document.signer_email = data.signer_email.lower().strip()
    document.email_sent_at = datetime.now(timezone.utc)
    db.commit()
    
    await notify_user(current_user.id, {"type": "updated"})
    
    expire = datetime.now(timezone.utc) + timedelta(days=30)
    magic_token = jwt.encode(
        {"sub": document.signer_email, "doc": secure_token, "exp": expire}, 
        SECRET_KEY, 
        algorithm=ALGORITHM
    )
    
    magic_link = f"http://localhost:8080/sign.html?token={secure_token}&magic={magic_token}"
    
    print(f"\n{'='*60}")
    print(f"📧 [SIMULATED EMAIL] SENT TO: {document.signer_email}")
    print(f"Subject: {current_user.full_name} sent you a document to sign")
    print(f"Link: {magic_link}")
    print(f"{'='*60}\n")
    
    return {"message": "Signer email saved successfully."}

@router.post("/verify-access/{secure_token}")
@limiter.limit("5/minute")
def verify_access(request: Request, secure_token: str, data: VerifyAccessRequest, db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
        
    if not document.signer_email:
        return {"access_granted": True}
        
    if document.signer_email.lower() == data.email.lower().strip():
        expire = datetime.now(timezone.utc) + timedelta(days=1)
        magic_token = jwt.encode(
            {"sub": document.signer_email, "doc": secure_token, "exp": expire}, 
            SECRET_KEY, 
            algorithm=ALGORITHM
        )
        return {"access_granted": True, "magic_token": magic_token}
    else:
        raise HTTPException(status_code=403, detail="Unauthorized email address.")

class SignDocumentRequest(BaseModel):
    signature_data: list
    signer_name: Optional[str] = None
    signer_email: Optional[str] = None
    signer_timestamp: Optional[str] = None

def vectors_to_image(paths, width=600, height=200):
    img = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    
    for path in paths:
        if len(path) < 2:
            continue
        points = [(pt["x"] * width, pt["y"] * height) for pt in path]
        draw.line(points, fill=(0, 0, 0, 255), width=4)
        
    img_path = "/tmp/temp_signature.png"
    img.save(img_path, "PNG")
    return img_path

def find_project_file(filename: str) -> Optional[str]:
    if os.path.exists(filename):
        return filename
    
    current_dir = os.path.dirname(os.path.abspath(__file__))
    path_in_current = os.path.join(current_dir, filename)
    if os.path.exists(path_in_current):
        return path_in_current
        
    parent_dir = os.path.dirname(current_dir)
    path_in_parent = os.path.join(parent_dir, filename)
    if os.path.exists(path_in_parent):
        return path_in_parent
        
    return None

def get_unicode_font_path():
    return find_project_file("arial.TTF")

def apply_digital_seal(pdf_path: str):
    cert_path = find_project_file("fastsign.p12")
    
    if not cert_path:
        print("❌ Certificate not found! The container cannot see 'fastsign.p12'.")
        return

    try:
        signer = signers.SimpleSigner.load_pkcs12(cert_path, passphrase=b'fastsign123')
        
        with open(pdf_path, 'r+b') as f:
            w = IncrementalPdfFileWriter(f)
            meta = signers.PdfSignatureMetadata(
                field_name='FastSign_Digital_Seal',
                location='FastSign Server',
                reason='Tamper-Evident Security Seal (eIDAS compliant)',
            )
            signers.sign_pdf(w, meta, signer=signer, in_place=True)
            
        print("✅ Cryptographic seal applied successfully (in-place)!")
    except Exception as e:
        print(f"❌ Failed to apply digital seal: {e}")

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

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        client_ip = forwarded_for.split(",")[0].strip()
    else:
        client_ip = request.client.host or "Unknown IP"

    signer_email = data.signer_email or document.signer_email or "Unknown Email"
    signer_name = data.signer_name or "Authorized Signer"
    
    if data.signer_timestamp:
        signed_time_display = data.signer_timestamp
    else:
        signed_time_display = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    sig_img_path = vectors_to_image(data.signature_data)

    pdf_doc = fitz.open(document.file_url)
    page = pdf_doc.new_page(width=595, height=842)
    
    page.draw_rect(fitz.Rect(30, 30, 565, 812), color=(0.9, 0.9, 0.9), width=1)
    
    logo_font_size = 22
    logo_text = "FastSign"
    text_width = fitz.get_text_length(logo_text, fontname="hebo", fontsize=logo_font_size)
    
    page.insert_text(fitz.Point(50, 70), logo_text, fontsize=logo_font_size, fontname="hebo", color=(0, 0, 0))
    
    page.insert_text(fitz.Point(50 + text_width, 70), ".", fontsize=logo_font_size, fontname="hebo", color=(37/255, 99/255, 235/255))
    
    page.insert_text(fitz.Point(50, 100), "DIGITAL SIGNATURE AUDIT TRAIL", fontsize=13, fontname="hebo", color=(0.2, 0.2, 0.2))
    page.draw_line(fitz.Point(50, 115), fitz.Point(545, 115), color=(0.8, 0.8, 0.8), width=1)

    unicode_font_file = get_unicode_font_path()
    font_name_to_use = "hebo"

    if unicode_font_file:
        page.insert_font(fontname="UniversalFont", fontfile=unicode_font_file)
        font_name_to_use = "UniversalFont"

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
        current_font = font_name_to_use if unicode_font_file else "hebo"
        
        page.insert_text(
            fitz.Point(50, y), 
            label, 
            fontsize=10, 
            fontname=current_font, 
            color=(0.3, 0.3, 0.3)
        )
        
        page.insert_text(
            fitz.Point(170, y), 
            str(val), 
            fontsize=10, 
            fontname=current_font,
            color=(0, 0, 0)
        )
        y += 25

    page.draw_line(fitz.Point(50, y + 10), fitz.Point(545, y + 10), color=(0.8, 0.8, 0.8), width=1)
    
    page.insert_text(fitz.Point(50, y + 40), "Digital Signature:", fontsize=11, fontname="hebo")
    sig_rect = fitz.Rect(50, y + 55, 300, y + 155)
    page.insert_image(sig_rect, filename=sig_img_path)
    
    page.insert_text(
        fitz.Point(50, 780), 
        "This document was electronically signed via FastSign in compliance with eIDAS & global regulations.", 
        fontsize=8, fontname="hebo", color=(0.5, 0.5, 0.5)
    )

    signed_filename = f"signed_{document.secure_token}.pdf"

    signed_file_path = os.path.join(SIGNED_DIR, signed_filename)
    pdf_doc.save(signed_file_path)
    pdf_doc.close()
    
    if os.path.exists(sig_img_path):
        os.remove(sig_img_path)
        
    await asyncio.to_thread(apply_digital_seal, signed_file_path)
    
    document.status = "signed"
    document.signed_file_url = signed_file_path
    document.signer_email = signer_email
    document.signed_at = datetime.now(timezone.utc)
    db.commit()
    await notify_user(document.owner_id, {"type": "updated"})

    document.status = "signed"
    document.signed_file_url = signed_file_path
    document.signer_email = signer_email
    document.signed_at = datetime.now(timezone.utc)
    db.commit()
    await notify_user(document.owner_id, {"type": "updated"})

    if document.owner and document.owner.email_notifications:
        print(f"\n📧 EMAIL NOTIFICATION: [{signer_email}] signed [{document.title}]\n")

    expire = datetime.now(timezone.utc) + timedelta(days=30)
    magic_token = jwt.encode(
        {"sub": signer_email, "doc": secure_token, "exp": expire}, 
        SECRET_KEY, 
        algorithm=ALGORITHM
    )
    
    download_url = f"http://localhost:8000/documents/view-signed/{secure_token}?magic={magic_token}"

    print(f"\n{'='*60}")
    print(f"🎉 [DOCUMENT SIGNED SUCCESS]")
    print(f"📍 Client IP: {client_ip}")
    print(f"🕒 Signed Local Time: {signed_time_display}")
    print(f"🔗 Download Link: {download_url}")
    print(f"{'='*60}\n")

    return {"message": "Document signed successfully!", "download_url": download_url}

@router.get("/view-signed/{secure_token}")
def view_signed_document(
    secure_token: str, 
    request: Request,
    magic: Optional[str] = Query(None), 
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()
    if not document or not document.signed_file_url or not os.path.exists(document.signed_file_url):
        raise HTTPException(status_code=404, detail="Signed document not found.")

    is_authorized = False
    if not document.signer_email:
        is_authorized = True

    token = request.cookies.get("fastsign_token")

    if token:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            if document.owner and document.owner.email == payload.get("sub"):
                is_authorized = True
        except JWTError:
            pass

    if magic and document.signer_email:
        try:
            payload = jwt.decode(magic, SECRET_KEY, algorithms=[ALGORITHM])
            if payload.get("sub") == document.signer_email and payload.get("doc") == secure_token:
                is_authorized = True
        except JWTError:
            pass

    if not is_authorized:
        raise HTTPException(status_code=403, detail="Access Denied. You are not authorized to view this document.")
        
    encoded_title = quote(f"Signed_{document.title}.pdf")
    return FileResponse(
        document.signed_file_url, 
        media_type="application/pdf", 
        headers={"Content-Disposition": f"inline; filename*=utf-8''{encoded_title}"}
    )

@router.get("/{secure_token}/status")
def get_document_status(secure_token: str, request: Request, email: Optional[str] = None, magic: Optional[str] = None, authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    document = db.query(Document).filter(Document.secure_token == secure_token).first()

    document = db.query(Document).filter(Document.secure_token == secure_token).first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found or deleted")

    is_owner = False

    jwt_token = request.cookies.get("fastsign_token")
    if jwt_token:
        try:
            payload = jwt.decode(jwt_token, SECRET_KEY, algorithms=[ALGORITHM])
            token_email = payload.get("sub")
            if document.owner and document.owner.email == token_email:
                is_owner = True
        except JWTError:
            pass

    if not is_owner and not document.is_viewed:
        document.is_viewed = True
        db.commit()
        if document.owner and document.owner.email_notifications:
            client_identifier = document.signer_email if document.signer_email else "An unknown client"
            print(f"\n📧 EMAIL NOTIFICATION: [{client_identifier}] opened [{document.title}]\n")
    
    is_verified = False
    if document.signer_email:
        if email and document.signer_email.lower().strip() == email.lower().strip():
            is_verified = True
        
        elif magic and magic != "true":
            try:
                payload = jwt.decode(magic, SECRET_KEY, algorithms=[ALGORITHM])
                token_email = payload.get("sub")
                token_doc = payload.get("doc")
                
                if token_email == document.signer_email and token_doc == secure_token:
                    is_verified = True
            except JWTError:
                pass

    sender_name = document.owner.full_name if document.owner else "Secure Sender"
    sender_email = document.owner.email if document.owner else ""

    return {
        "status": document.status,
        "title": document.title,
        "sender_name": sender_name,
        "sender_email": sender_email,
        "signer_email": document.signer_email,
        "requires_verification": bool(document.signer_email) and not is_verified
    }

class RenameDocumentRequest(BaseModel):
    new_title: str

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

    if document.file_url and os.path.exists(document.file_url):
        os.remove(document.file_url)
        
    if document.signed_file_url and os.path.exists(document.signed_file_url):
        os.remove(document.signed_file_url)
        
    db.delete(document)
    db.commit()
    await notify_user(current_user.id, {"type": "updated"})
    return {"message": "Document deleted successfully"}

@router.get("/templates/all")
def get_user_templates(db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    templates = db.query(Template).filter(Template.owner_id == current_user.id).order_by(Template.created_at.desc()).all()
    return [{
        "id": t.id,
        "title": t.title,
        "created_at": t.created_at.isoformat() if t.created_at else None
    } for t in templates]

@router.post("/templates/upload")
@limiter.limit("100/hour")
async def upload_template(
    request: Request,
    file: UploadFile = File(...), 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    if file.content_type != "application/pdf" and not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    file_bytes = await file.read()

    if len(file_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File size exceeds the 5MB limit.")

    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Security Alert: Invalid PDF signature (Magic bytes mismatch).")

    try:
        pdf_check = fitz.open(stream=file_bytes, filetype="pdf")
        pdf_check.close()
    except Exception:
        raise HTTPException(status_code=400, detail="Security Alert: Corrupted or disguised file detected.")
    
    filename = f"{uuid.uuid4()}_{file.filename}"
    file_path = os.path.join(TEMPLATE_DIR, filename)
    
    with open(file_path, "wb") as buffer:
        buffer.write(file_bytes)
        
    title = os.path.splitext(file.filename)[0]
    
    new_template = Template(
        title=title,
        file_path=file_path,
        owner_id=current_user.id
    )
    db.add(new_template)
    db.commit()
    db.refresh(new_template)
    
    return {"message": "Template created successfully", "id": new_template.id}

@router.put("/templates/{template_id}/rename")
async def rename_template(
    template_id: str, 
    data: RenameDocumentRequest, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
        
    template.title = data.new_title.strip()
    db.commit()
    await notify_user(current_user.id, {"type": "updated"})
    return {"message": "Template renamed successfully"}

@router.post("/templates/{template_id}/use")
async def use_template(
    request: Request,
    template_id: str, 
    data: UseTemplateRequest, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    if current_user.subscription_plan != "pro" and current_user.total_uploads >= 5:
        raise HTTPException(
            status_code=403, 
            detail="You have reached the limit of 5 free documents. Please upgrade to Pro for unlimited access."
        )
    
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template or not os.path.exists(template.file_path):
        raise HTTPException(status_code=404, detail="Template not found.")
        
    new_filename = f"{uuid.uuid4()}_from_template.pdf"
    new_file_path = os.path.join(UPLOAD_DIR, new_filename)
    shutil.copyfile(template.file_path, new_file_path)
    
    secure_token = str(uuid.uuid4())
    new_doc = Document(
        title=template.title,
        file_url=new_file_path,
        secure_token=secure_token,
        signer_email=data.signer_email,
        owner_id=current_user.id
    )
    client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if request.headers.get("x-forwarded-for") else request.client.host
    new_log = ActivityLog(user_id=current_user.id, action="USE_TEMPLATE", details=f"Generated document from template: {template.title}", ip_address=client_ip)
    db.add(new_log)

    current_user.total_uploads = (current_user.total_uploads or 0) + 1
    db.commit()
    db.refresh(new_doc)
    
    await notify_user(current_user.id, {"type": "created"})
    
    return {
        "message": "Document generated from template",
        "secure_token": secure_token,
        "signing_url": f"{FRONTEND_URL}/sign.html?token={secure_token}"
    }

@router.delete("/templates/{template_id}")
async def delete_template(template_id: str, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
        
    if os.path.exists(template.file_path):
        os.remove(template.file_path)
        
    db.delete(template)
    db.commit()

    await notify_user(current_user.id, {"type": "updated"})

    return {"message": "Template deleted successfully"}

@router.get("/templates/{template_id}/view")
def view_template(template_id: str, db: Session = Depends(get_db), current_user = Depends(get_current_user)):
    template = db.query(Template).filter(Template.id == template_id, Template.owner_id == current_user.id).first()
    if not template or not os.path.exists(template.file_path):
        raise HTTPException(status_code=404, detail="Template not found")
    
    encoded_title = quote(f"{template.title}.pdf")
    return FileResponse(
        template.file_path, 
        media_type="application/pdf", 
        headers={"Content-Disposition": f"inline; filename*=utf-8''{encoded_title}"}
    )