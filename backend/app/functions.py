from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from app import models
from app.database import SessionLocal, get_db
from typing import Optional
import asyncio, os, unicodedata, smtplib, jwt
from PIL import Image, ImageDraw
from slowapi import Limiter
from slowapi.util import get_remote_address
from pyhanko.sign import signers
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from passlib.context import CryptContext
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from jose import jwt, JWTError
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM")
FRONTEND_URL = os.getenv("FRONTEND_URL")
SESSION_ABSOLUTE_CAP_DAYS = 60
subscribers: dict[int, list[asyncio.Queue]] = {}
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
limiter = Limiter(key_func=get_remote_address)
sender_email = os.getenv("SUPER_ADMIN_EMAIL")
sender_password = os.getenv("SUPER_SENDER_PASSWORD")

async def notify_user(user_id: int, payload: dict):
    for queue in subscribers.get(user_id, []):
        await queue.put(payload)

def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')
    
    text = text.lower()
    
    text = text.replace('ς', 'σ')
    
    return text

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
        print("Certificate not found! The container cannot see 'fastsign.p12'.")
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
            
        print("Cryptographic seal applied successfully (in-place)!")
    except Exception as e:
        print(f"Failed to apply digital seal: {e}")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict, expires_delta: timedelta | None = None, issued_at: datetime | None = None):
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(days=7)

    iat = issued_at or datetime.now(timezone.utc)
    to_encode.update({"exp": expire, "iat": iat})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def send_real_email(receiver_email: str, verify_url: str):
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

async def cleanup_deleted_documents():
    while True:
        try:
            db = SessionLocal()
            
            seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
            
            expired_docs = db.query(models.Document).filter(
                models.Document.is_deleted == True,
                models.Document.deleted_at <= seven_days_ago
            ).all()

            for doc in expired_docs:
                if doc.file_url and os.path.exists(doc.file_url):
                    try:
                        os.remove(doc.file_url)
                    except Exception as e:
                        print(f"Failed to remove file {doc.file_url}: {e}")
                
                if doc.signed_file_url and os.path.exists(doc.signed_file_url):
                    try:
                        os.remove(doc.signed_file_url)
                    except Exception as e:
                        print(f"Failed to remove signed file {doc.signed_file_url}: {e}")
                
                db.delete(doc)
            
            if expired_docs:
                db.commit()
                print(f"Cleanup Task: Permanently deleted {len(expired_docs)} documents.")
                
            db.close()
            
        except Exception as e:
            print(f"Error in background cleanup task: {e}")
            
        await asyncio.sleep(86400)

def get_current_user(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get("fastsign_token")
    
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        if payload.get("type") != "session":
            # Prevents email-verification or password-reset tokens (which
            # carry the same signature/secret) from being used to
            # authenticate as if they were a real login session.
            raise HTTPException(status_code=401, detail="Invalid token type")
    except (JWTError, Exception):
        raise HTTPException(status_code=401, detail="Could not validate credentials")
        
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
        
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified")

    iat_raw = payload.get("iat")
    original_iat = datetime.fromtimestamp(iat_raw, tz=timezone.utc) if iat_raw else datetime.now(timezone.utc)

    if datetime.now(timezone.utc) - original_iat > timedelta(days=SESSION_ABSOLUTE_CAP_DAYS):
        raise HTTPException(status_code=401, detail="session_max_age_exceeded")

    new_token = create_access_token(
        data={"sub": user.email, "type": "session"},
        expires_delta=timedelta(days=7),
        issued_at=original_iat
    )
    response.set_cookie(
        key="fastsign_token",
        value=new_token,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=7 * 24 * 60 * 60
    )

    return user