from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Request, Header, Query, Form, Response, Body
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import EmailStr
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import or_
from datetime import datetime, timedelta, timezone
from app.db.models import Document, User, Template, ActivityLog, DocumentActivity, DocumentSignatureField, DocumentSigner, DocumentRecipientField, DocumentRecipientFieldValue, DocumentPdfField
from app.db import models
from app.db.database import get_db, SessionLocal
from app.core.security import limiter, get_current_user, SESSION_ABSOLUTE_CAP_DAYS
from app.core.config import settings
from app.functions import normalize_text
from app.services.realtime import (notify_user, notify_document_event, subscribe_user, unsubscribe_user)
from app.services.pdf_service import (
    vectors_to_image, get_unicode_font_path, apply_digital_seal,
    prepare_document_upload_pdf,
)
from app.services.pdf_constraints import validated_pdf_filename, require_existing_pdf_pages, pdf_page_count
from app.services.pdf_preview_cache import render_pdf_preview
from app.services.file_storage import atomic_write_bytes, atomic_copy_file, remove_files_best_effort, enqueue_file_deletions
from app.services.email_service import send_multi_signer_reminder_email, send_reminder_email, create_signing_magic_token
from app.services.email_abuse import (OutboundEmailLimitExceeded, reserve_outbound_emails)
from app.services.account_abuse import (AccountCreationLimitExceeded, reserve_account_creations)
from app.schemas import documents as schemas
from urllib.parse import quote
from typing import Optional
import pymupdf as fitz
from PIL import Image
import asyncio, json, os, uuid, shutil, re, hashlib, stripe
from jose import jwt, JWTError
from dotenv import load_dotenv

load_dotenv()

router = APIRouter(prefix="/documents", tags=["Documents"])

UPLOAD_DIR = "uploads"
SIGNED_DIR = "signed_documents"
TEMPLATE_DIR = "templates_storage"
FRONTEND_URL = settings.FRONTEND_URL
SECRET_KEY = settings.SECRET_KEY
ALGORITHM = settings.ALGORITHM

def _reserve_emails_or_429(
    db: Session,
    current_user,
    items: list[dict]
):
    try:
        reserve_outbound_emails(
            db,
            current_user.id,
            items
        )

    except OutboundEmailLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc)
        )

def _reserve_creation_or_429(
    db: Session,
    current_user,
    operations: list[str]
):
    try:
        reserve_account_creations(
            db,
            current_user.id,
            operations
        )

    except AccountCreationLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={
                "Retry-After":
                    str(exc.retry_after)
            }
        )
     
def _document_activity_exists(
    db: Session,
    document: Document,
    event_type: str,
    actor_email: Optional[str] = None
) -> bool:

    query = db.query(DocumentActivity).filter(
        DocumentActivity.document_id == document.id,
        DocumentActivity.event_type == event_type
    )

    if actor_email:
        query = query.filter(
            DocumentActivity.actor_email ==
            actor_email.lower().strip()
        )
    else:
        query = query.filter(
            DocumentActivity.actor_email.is_(None)
        )

    return query.first() is not None

def _add_document_activity(
    db: Session,
    document: Document,
    event_type: str,
    actor_email: Optional[str] = None,
    details: Optional[str] = None
):
    activity = DocumentActivity(
        document_id=document.id,
        event_type=event_type,
        actor_email=(
            actor_email.lower().strip()
            if actor_email
            else None
        ),
        details=details
    )

    db.add(activity)


def _is_document_owner(request: Request, document: Document) -> bool:
    token = request.cookies.get("fastsign_token")
    owner = document.owner
    if not token or not owner or not owner.is_verified:
        return False

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "session" or payload.get("sub") != owner.email:
            return False
        if int(payload.get("sv", 0)) != (owner.session_version or 0):
            return False
        issued_at = datetime.fromtimestamp(int(payload["iat"]), tz=timezone.utc)
        return datetime.now(timezone.utc) - issued_at <= timedelta(days=SESSION_ABSOLUTE_CAP_DAYS)
    except (JWTError, KeyError, ValueError, TypeError, OverflowError, OSError):
        return False

def _signing_session_cookie_name(
    secure_token: str,
    signer_id: Optional[str] = None
) -> str:
    raw_value = f"{secure_token}:{signer_id or 'single'}"

    digest = hashlib.sha256(
        raw_value.encode("utf-8")
    ).hexdigest()[:32]

    return f"fastsign_signing_{digest}"

def _get_signing_session(
    request: Request,
    document: Document,
    signer_id: Optional[str] = None
):
    cookie_name = _signing_session_cookie_name(
        document.secure_token,
        signer_id
    )

    session_token = request.cookies.get(cookie_name)

    if not session_token:
        return None

    try:
        payload = jwt.decode(
            session_token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )
    except JWTError:
        return None

    if payload.get("type") != "signing_session":
        return None
    if (payload.get("exp") is None or payload.get("iat") is None):
        return None
    if payload.get("doc") != document.secure_token:
        return None

    token_email = str(payload.get("sub") or "").lower().strip()

    if document.signers:
        if not signer_id:
            return None

        signer = next(
            (
                s
                for s in document.signers
                if s.id == signer_id
            ),
            None
        )

        if not signer:
            return None

        if payload.get("signer") != signer.id:
            return None

        if token_email != signer.email.lower().strip():
            return None

        return payload

    if document.signer_email:
        if payload.get("signer") is not None:
            return None

        if token_email != document.signer_email.lower().strip():
            return None

        return payload

    return None

def _client_ip(request: Request) -> str:
    # Never trust user-supplied X-Forwarded-For here. Deploy behind a
    # correctly configured trusted proxy if the real client IP is needed.
    return request.client.host if request.client else "Unknown IP"

def _is_document_expired(document: Document) -> bool:
    if document.status == "signed":
        return False

    if document.expires_on is None:
        return False

    return datetime.now(timezone.utc).date() > document.expires_on


def _raise_if_document_expired(document: Document):
    if _is_document_expired(document):
        raise HTTPException(
            status_code=410,
            detail="document_expired"
        )

def _raise_if_document_cancelled(document: Document):
    if document.status == "cancelled":
        raise HTTPException(
            status_code=410,
            detail="document_cancelled"
        )

def _raise_if_document_declined(document: Document):
    if document.status == "declined":
        raise HTTPException(
            status_code=410,
            detail="document_declined"
        )
    
def _require_document_editable(document: Document) -> None:
    """Allow agreement configuration changes only before first recipient access/invitation."""
    if (
        document.is_deleted
        or document.status != "pending"
        or document.email_sent_at is not None
        or document.is_viewed
        or _is_document_expired(document)
        or any(
            signer.invited_at is not None or signer.status != "pending"
            for signer in document.signers
        )
    ):
        raise HTTPException(
            status_code=409,
            detail="This agreement can no longer be edited after sharing, signing, or closing.",
        )

def _expiration_change_mode(document: Document) -> str:
    if (
        document.is_deleted
        or document.status != "pending"
        or _is_document_expired(document)
    ):
        return "locked"

    shared = (
        document.email_sent_at is not None
        or bool(document.is_viewed)
        or any(
            s.invited_at is not None or s.status != "pending"
            for s in document.signers
        )
    )

    if not shared:
        return "edit"

    return "set" if document.expires_on is None else "extend"

def _pending_expiration_recipients(document: Document) -> list[str]:
    if document.signers:
        return [
            s.email
            for s in document.signers
            if s.invited_at is not None
            and s.status == "pending"
        ]

    if document.signer_email and document.email_sent_at is not None:
        return [document.signer_email]

    return []

os.makedirs(TEMPLATE_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(SIGNED_DIR, exist_ok=True)

@router.post("/upload")
@limiter.limit("100/hour")
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    signer_email: Optional[EmailStr] = Form(None),
    is_template: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    if current_user.subscription_plan != "pro" and current_user.total_uploads >= 5:
        raise HTTPException(
            status_code=403, 
            detail="You have reached the limit of 5 free documents. Please upgrade to Pro for unlimited access."
        )
    
    # Upload metadata belongs to the client. Validate it before using it in paths.
    safe_filename, title = validated_pdf_filename(file.filename)

    MAX_PDF_BYTES = 5 * 1024 * 1024
    file_bytes = await file.read(MAX_PDF_BYTES + 1)

    if len(file_bytes) > MAX_PDF_BYTES:
        raise HTTPException(status_code=400, detail="File size exceeds the 5MB limit.")

    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Security Alert: Invalid PDF signature (Magic bytes mismatch).")

    save_as_template_requested = (bool(is_template)and is_template.lower() in {"true", "1", "yes"})

    creation_operations = [
        "document_upload"
    ]

    if save_as_template_requested:
        creation_operations.append(
            "template_upload"
        )

    _reserve_creation_or_429(
        db,
        current_user,
        creation_operations
    )

    quota_user = (
        db.query(User)
        .filter(User.id == current_user.id)
        .populate_existing()
        .with_for_update()
        .one()
    )
    if quota_user.subscription_plan != "pro" and (quota_user.total_uploads or 0) >= 5:
        raise HTTPException(status_code=403, detail="Limit reached. Please upgrade to Unlimited.")

    try:
        # PDF parsing, watermarking and serialization are CPU-heavy.
        # Keep all PyMuPDF objects in the worker thread, not the event loop.
        final_file_bytes = await asyncio.to_thread(
            prepare_document_upload_pdf,
            file_bytes,
            quota_user.subscription_plan != "pro",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Security Alert: Corrupted or disguised file detected."
        ) from exc

    filename = f"{uuid.uuid4()}_{safe_filename}"
    file_path = os.path.join(UPLOAD_DIR, filename)

    # Avoid exposing a partially written PDF to concurrent readers.
    await asyncio.to_thread(atomic_write_bytes, file_path, final_file_bytes)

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
    if save_as_template_requested:
        template_filename = f"{uuid.uuid4()}_{safe_filename}"
        template_path = os.path.join(TEMPLATE_DIR, template_filename)
        await asyncio.to_thread(atomic_copy_file, file_path, template_path)
        
        new_template = Template(
            title=title,
            file_path=template_path,
            owner_id=current_user.id
        )
        db.add(new_template)
        saved_as_template = True

    client_ip = _client_ip(request)
    new_log = ActivityLog(user_id=current_user.id, action="UPLOAD", details=f"Uploaded file: {title}", ip_address=client_ip)
    db.add(new_log)

    if quota_user.subscription_plan != "pro":
        quota_user.total_uploads = (quota_user.total_uploads or 0) + 1

    db.commit()
    db.refresh(new_doc)
    if saved_as_template:
        db.refresh(new_template)

    await notify_user(
        current_user.id,
        {
            "type": "document_event",
            "document_token": str(new_doc.secure_token),
            "event": "created",
            "upload_limit_reached": (
                current_user.subscription_plan != "pro"
                and (current_user.total_uploads or 0) >= 5
            )
        }
    )

    return {
        "message": "Document uploaded successfully",
        "secure_token": secure_token,
        "title": new_doc.title,
        "is_template": saved_as_template,
        "template_id": new_template.id if saved_as_template else None
    }

def _document_list_item(
    document: Document
):
    data = {
        "secure_token": document.secure_token,
        "title": document.title,
        "status": document.status,
        "signer_email": document.signer_email,
        "email_sent_at": document.email_sent_at,
        "expires_on": document.expires_on,
        "created_at": document.created_at,
        "signed_at": document.signed_at,
        "reminder_sent": document.reminder_sent,
        "is_viewed": document.is_viewed,
        "is_deleted": document.is_deleted,
        "deleted_at": document.deleted_at,
    }

    payment = document.payment

    data["payment"] = (
        {
            "id": payment.id,
            "amount_cents":
                payment.amount_cents,
            "currency":
                payment.currency.upper(),
            "status":
                payment.status
        }
        if payment
        else None
    )

    data["has_signers"] = bool(
        document.signers
    )

    data["expiration_edit_mode"] = _expiration_change_mode(document)

    data["multi_signers_sent"] = (
        len(document.signers) >= 2
        and all(
            signer.invited_at is not None
            for signer in document.signers
        )
    )

    return data

@router.get("/recent")
def get_recent_documents(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    recent_docs = (
        db.query(Document)
        .options(
            selectinload(Document.payment),
            selectinload(Document.signers)
        )
        .filter(
            Document.owner_id
            == current_user.id,
            Document.is_deleted == False
        )
        .order_by(Document.created_at.desc())
        .limit(4)
        .all()
    )

    return [
        _document_list_item(document)
        for document in recent_docs
    ]


def _sse_session_is_valid(user_id: str, session_version: int) -> bool:
    # The long-lived stream never owns a SQLAlchemy session.
    with SessionLocal() as db:
        row = (
            db.query(User.session_version, User.is_verified)
            .filter(User.id == user_id)
            .first()
        )
        return bool(
            row and row.is_verified
            and (row.session_version or 0) == session_version
        )


def _authenticate_sse(request: Request) -> tuple[str, int, str | None]:
    """Authenticate once and close the DB session BEFORE streaming.

    Unlike Depends(get_current_user) + its yielded get_db dependency,
    this never holds a database session throughout a potentially
    hours-long EventSource connection.
    """
    cookie_response = Response()
    with SessionLocal() as db:
        user = get_current_user(request, cookie_response, db)
        return (
            user.id,
            user.session_version or 0,
            cookie_response.headers.get("set-cookie"),
        )


@router.get("/stream")
async def stream_documents(
    request: Request,
    identity: tuple[str, int, str | None] = Depends(_authenticate_sse)
):
    payload = jwt.decode(
        request.cookies["fastsign_token"],
        SECRET_KEY,
        algorithms=[ALGORITHM]
    )
    expires_at = int(payload["exp"])
    absolute_expires_at = int(payload["iat"]) + SESSION_ABSOLUTE_CAP_DAYS * 86400
    user_id, session_version, refreshed_cookie = identity
    queue = await subscribe_user(user_id)

    async def event_generator():
        try:
            yield "retry: 5000\n\n"
            while True:
                if await request.is_disconnected():
                    break

                try:
                    data = await asyncio.wait_for(queue.get(), timeout=20)
                except asyncio.TimeoutError:
                    data = None

                now = datetime.now(timezone.utc).timestamp()
                if now >= min(expires_at, absolute_expires_at):
                    break
                if not await asyncio.to_thread(
                    _sse_session_is_valid, user_id, session_version
                ):
                    break

                yield (
                    f"data: {json.dumps(data)}\n\n"
                    if data is not None else ": keep-alive\n\n"
                )

        except asyncio.CancelledError:
            raise
        finally:
            unsubscribe_user(user_id, queue)

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }
    if refreshed_cookie:
        headers["Set-Cookie"] = refreshed_cookie

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=headers
    )

@router.get("/all")
def get_all_documents(skip: int = 0, limit: int = 6, search: str = "", current_user = Depends(get_current_user), db: Session = Depends(get_db)):
    skip = max(skip, 0)
    limit = max(1, min(limit, 50))

    query = db.query(Document).filter(
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    )

    if search.strip():
        normalized_search = normalize_text(search.strip())

        search_query = query.filter(
            or_(
                Document.title_search.contains(
                    normalized_search,
                    autoescape=True
                ),
                Document.signer_email_search.contains(
                    normalized_search,
                    autoescape=True
                )
            )
        )

        total_docs = search_query.count()

        paginated_docs = (
            search_query
            .options(
                selectinload(Document.payment),
                selectinload(Document.signers)
            )
            .order_by(
                Document.created_at.desc(),
                Document.id.desc()
            )
            .offset(skip)
            .limit(limit)
            .all()
        )
    else:
        total_docs = query.count()
        paginated_docs = query.options(
            selectinload(Document.payment),
            selectinload(Document.signers)
        ).order_by(
            Document.created_at.desc(),
            Document.id.desc()
        ).offset(skip).limit(limit).all()

    return {
        "total": total_docs,
        "items": [
            _document_list_item(document)
            for document in paginated_docs
        ]
    }

@router.get("/view/{secure_token}")
def view_document(
    secure_token: str, 
    request: Request,
    signer: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).first()

    if not document or not os.path.exists(document.file_url):
        raise HTTPException(
            status_code=404,
            detail="Document not found or deleted."
        )

    is_authorized = _is_document_owner(
        request,
        document
    )

    if not is_authorized:
        _raise_if_document_cancelled(document)
        _raise_if_document_declined(document)
        _raise_if_document_expired(document)

    if not is_authorized:
        if document.signers or document.signer_email:
            is_authorized = (
                _get_signing_session(
                    request,
                    document,
                    signer
                )
                is not None
            )
        else:
            # Documents without an assigned recipient keep
            # the existing public-link behaviour.
            is_authorized = True

    if not is_authorized:
        raise HTTPException(
            status_code=403,
            detail="Access Denied. You are not authorized to view this document."
        )

    encoded_title = quote(f"{document.title}.pdf")
    return FileResponse(
        document.file_url, 
        media_type="application/pdf", 
        headers={
            "Content-Disposition": f"inline; filename*=utf-8''{encoded_title}",
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache"
        }
    )

@router.get("/info/{secure_token}")
def get_document_info(
    secure_token: str,
    request: Request,
    signer: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    is_authorized = _is_document_owner(
        request,
        document
    )

    if not is_authorized:
        _raise_if_document_cancelled(document)
        _raise_if_document_declined(document)
        _raise_if_document_expired(document)

    if not is_authorized:
        if document.signers or document.signer_email:
            is_authorized = (
                _get_signing_session(
                    request,
                    document,
                    signer
                )
                is not None
            )
        else:
            is_authorized = True

    if not is_authorized:
        raise HTTPException(
            status_code=403,
            detail="Access Denied."
        )

    owner = db.query(User).filter(
        User.id == document.owner_id
    ).first()

    return {
        "title": document.title,
        "status": document.status,
        "created_at": document.created_at,
        "owner_name": owner.full_name if owner else "Unknown Sender",
        "owner_email": owner.email if owner else "",
        "requires_verification": False
    }

@router.post("/{secure_token}/signing-session")
@limiter.limit("30/minute")
def create_signing_session(
    secure_token: str,
    request: Request,
    response: Response,
    magic: str = Body(..., min_length=1, max_length=4096),
    signer: Optional[str] = Body(None),
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)

    can_continue_payment = bool(
        document.status == "signed"
        and document.payment
        and document.payment.status
            in {
                "unpaid",
                "failed",
                "processing"
            }
    )

    if not can_continue_payment:
        _raise_if_document_expired(document)

    try:
        magic_payload = jwt.decode(
            magic,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )
    except JWTError:
        raise HTTPException(
            status_code=403,
            detail="Invalid or expired signing link"
        )
    
    if (magic_payload.get("type") != "signing_magic"):
        raise HTTPException(
            status_code=403,
            detail="Invalid signing link"
        )

    if magic_payload.get("doc") != secure_token:
        raise HTTPException(
            status_code=403,
            detail="Invalid signing link"
        )

    if document.signers:
        if not signer:
            raise HTTPException(
                status_code=400,
                detail="Missing signer identifier"
            )

        current_signer = next(
            (
                s
                for s in document.signers
                if s.id == signer
            ),
            None
        )

        if not current_signer:
            raise HTTPException(
                status_code=404,
                detail="Signer not found"
            )
        if current_signer.status == "signed":
            raise HTTPException(
                status_code=410,
                detail=(
                    "This signing link is "
                    "no longer active"
                )
            )
        if document.status == "signed":
            raise HTTPException(
                status_code=410,
                detail="This signing link is no longer active"
            )

        token_email = str(
            magic_payload.get("sub") or ""
        ).lower().strip()

        if (
            token_email != current_signer.email.lower().strip()
            or magic_payload.get("signer") != current_signer.id
        ):
            raise HTTPException(
                status_code=403,
                detail="Invalid signing link"
            )

        session_email = current_signer.email
        session_signer_id = current_signer.id

    else:
        if not document.signer_email:
            raise HTTPException(
                status_code=400,
                detail="This document does not require a signing session"
            )

        if (document.status == "signed" and not can_continue_payment):
            raise HTTPException(
                status_code=410,
                detail=(
                    "This signing link is "
                    "no longer active"
                )
            )

        token_email = str(
            magic_payload.get("sub") or ""
        ).lower().strip()

        if (
            token_email != document.signer_email.lower().strip()
            or magic_payload.get("signer") is not None
        ):
            raise HTTPException(
                status_code=403,
                detail="Invalid signing link"
            )

        session_email = document.signer_email
        session_signer_id = None

    session_now = datetime.now(
        timezone.utc
    )

    session_expires_at = (
        session_now
        + timedelta(hours=12)
    )

    session_payload = {
        "type": "signing_session",
        "doc": secure_token,
        "sub": (
            session_email
            .lower()
            .strip()
        ),
        "signer": session_signer_id,
        "iat": session_now,
        "exp": session_expires_at
    }

    session_token = jwt.encode(
        session_payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )

    response.set_cookie(
        key=_signing_session_cookie_name(
            secure_token,
            session_signer_id
        ),
        value=session_token,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
        max_age=12 * 60 * 60
    )

    return {
        "message": "Signing session created"
    }

@router.post("/set-signer/{secure_token}")
@limiter.limit("500/day")
async def set_signer_email(
    request: Request,
    secure_token: str, 
    data: schemas.AssignSignerRequest, 
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()
    
    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found."
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _raise_if_document_expired(document)
    _require_document_editable(document)

    if document.signers:
        raise HTTPException(status_code=400, detail="This document already has multiple signers set up. Remove them first if you want to send it to a single recipient instead.")

    recipient_email = (
        data.signer_email
        .lower()
        .strip()
    )

    _reserve_emails_or_429(
        db,
        current_user,
        [{
            "document_id": document.id,
            "recipient_email": recipient_email,
            "email_type": "invitation"
        }]
    )

    # The email quota reservation commits, releasing the earlier lock.
    # Lock and recheck before changing the recipient.
    db.refresh(document, with_for_update=True)
    _require_document_editable(document)
    if document.signers:
        raise HTTPException(status_code=409, detail="Agreement already has signers")

    client_ip = _client_ip(request)
    new_log = ActivityLog(user_id=current_user.id, action="SEND_EMAIL", details=f"Sent document '{document.title}' to {data.signer_email.lower().strip()}", ip_address=client_ip)
    db.add(new_log)

    document.signer_email = recipient_email
    document.email_sent_at = datetime.now(timezone.utc)

    _add_document_activity(
        db,
        document,
        "sent",
        document.signer_email
    )

    db.commit()
    
    await notify_document_event(
        current_user.id,
        document.secure_token,
        "sent"
    )
    
    magic_token = create_signing_magic_token(
        document.signer_email,
        secure_token
    )

    magic_link = (
        f"{FRONTEND_URL}/sign.html"
        f"?token={secure_token}"
        f"#magic={magic_token}"
    )

    print(f"\n{'='*60}")
    print(f"📧 [SIMULATED EMAIL] SENT TO: {document.signer_email}")
    print(f"Subject: {current_user.full_name} sent you a document to sign")
    print(f"Link: {magic_link}")
    if document.expires_on:
        print(
            f"Signing deadline: {document.expires_on.isoformat()} "
            "(23:59 UTC)"
        )
    print(f"{'='*60}\n")
    
    return {"message": "Signer email saved successfully."}

def validate_recipient_field_values(
    document,
    submitted_values,
    signer_id=None
):
    # Single signer -> fields without signer assignment.
    # Multi signer -> common fields + fields assigned to this signer.
    if document.signers:
        allowed_fields = [
            field
            for field in document.recipient_fields
            if field.signer_id is None or field.signer_id == signer_id
        ]
    else:
        allowed_fields = [
            field
            for field in document.recipient_fields
            if field.signer_id is None
        ]

    allowed_by_id = {
        field.id: field
        for field in allowed_fields
    }

    submitted = {}

    for item in submitted_values:
        if item.field_id in submitted:
            raise HTTPException(
                status_code=400,
                detail="Duplicate recipient field value"
            )

        field = allowed_by_id.get(item.field_id)

        if not field:
            raise HTTPException(
                status_code=400,
                detail="Invalid recipient field"
            )

        raw_value = item.value

        if field.field_type == "checkbox":
            if not isinstance(raw_value, bool):
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid value for {field.label}"
                )

            if field.required and raw_value is not True:
                raise HTTPException(
                    status_code=400,
                    detail=f"{field.label} is required"
                )

            submitted[field.id] = "true" if raw_value else "false"
            continue

        value = "" if raw_value is None else str(raw_value).strip()

        if field.required and not value:
            raise HTTPException(
                status_code=400,
                detail=f"{field.label} is required"
            )

        if len(value) > 500:
            raise HTTPException(
                status_code=400,
                detail=f"{field.label} is too long"
            )

        if field.field_type == "number" and value:
            try:
                float(value)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"{field.label} must be a valid number"
                )

        if field.field_type == "date" and value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"{field.label} must be a valid date"
                )

        submitted[field.id] = value

    # Also detect required fields completely missing from payload
    for field in allowed_fields:
        if field.required and field.id not in submitted:
            raise HTTPException(
                status_code=400,
                detail=f"{field.label} is required"
            )

    return submitted

def save_recipient_field_values(
    db,
    document,
    values,
    signer_id=None
):
    query = db.query(DocumentRecipientFieldValue).filter(
        DocumentRecipientFieldValue.document_id == document.id
    )

    if signer_id is None:
        query = query.filter(
            DocumentRecipientFieldValue.signer_id.is_(None)
        )
    else:
        query = query.filter(
            DocumentRecipientFieldValue.signer_id == signer_id
        )

    # Prevent duplicates if for some reason the request is retried
    query.delete(synchronize_session=False)

    for field_id, value in values.items():
        db.add(
            DocumentRecipientFieldValue(
                document_id=document.id,
                field_id=field_id,
                signer_id=signer_id,
                value=value
            )
        )

def cleanup_completed_document_fields(
    db,
    document
):
    # Recipient values reference recipient fields,
    # so delete values first.
    db.query(
        DocumentRecipientFieldValue
    ).filter(
        DocumentRecipientFieldValue.document_id ==
        document.id
    ).delete(
        synchronize_session=False
    )

    # Remove placed PDF fields.
    db.query(
        DocumentPdfField
    ).filter(
        DocumentPdfField.document_id ==
        document.id
    ).delete(
        synchronize_session=False
    )

    # Remove recipient field definitions.
    db.query(
        DocumentRecipientField
    ).filter(
        DocumentRecipientField.document_id ==
        document.id
    ).delete(
        synchronize_session=False
    )

    # Signature positions are no longer needed
    # once the final signed PDF exists.
    db.query(
        DocumentSignatureField
    ).filter(
        DocumentSignatureField.document_id ==
        document.id
    ).delete(
        synchronize_session=False
    )

def get_dynamic_audit_signature_size(signature_paths):
    return 160, 40

def get_signer_initials(full_name: str) -> str:
    if not full_name:
        return "U"

    clean_name = re.sub(
        r"[^a-zA-Zα-ωΑ-ΩάέήίόύώΆΈΉΊΌΎΏ\s]",
        "",
        str(full_name)
    ).strip()

    if not clean_name:
        return "U"

    parts = re.split(r"\s+", clean_name)

    # Same behavior as the profile avatar
    if len(parts) >= 2:
        return (
            parts[0][0] +
            parts[1][0]
        ).upper()

    capital_letters = re.findall(
        r"[A-ZΆΈΉΊΌΎΏΑ-Ω]",
        clean_name
    )

    if len(capital_letters) >= 2:
        return (
            capital_letters[0] +
            capital_letters[1]
        ).upper()

    if len(clean_name) >= 2:
        return clean_name[:2].upper()

    return clean_name.upper() or "U"

def stamp_document_pdf_fields(
    pdf_doc,
    document,
    recipient_values,
    signer_name,
    signer_id=None
):
    """
    Writes Initials and Recipient Detail values
    at the positions configured in Prepare Document.
    """

    # Multi-signer:
    # only stamp fields assigned to the signer currently signing.
    if document.signers:
        pdf_fields = [
            field
            for field in document.pdf_fields
            if field.signer_id == signer_id
        ]

    # Single signer:
    # fields have no signer assignment.
    else:
        pdf_fields = [
            field
            for field in document.pdf_fields
            if field.signer_id is None
        ]

    if not pdf_fields:
        return

    recipient_fields_by_id = {
        field.id: field
        for field in document.recipient_fields
    }

    unicode_font_path = get_unicode_font_path()

    INITIALS_BOX_WIDTH = 80
    RECIPIENT_BOX_WIDTH = 140
    FIELD_BOX_HEIGHT = 28

    INITIALS_FONT_SIZE = 9
    RECIPIENT_FONT_SIZE = 9
    CHECKBOX_LABEL_FONT_SIZE = 8.5

    for field in pdf_fields:

        if not (1 <= field.page <= len(pdf_doc)):
            continue

        page = pdf_doc[field.page - 1]

        x = field.x * page.rect.width
        y = field.y * page.rect.height

        # -----------------------------------
        # INITIALS
        # -----------------------------------

        if field.field_type == "initials":

            initials = get_signer_initials(
                signer_name
            )

            if not initials:
                continue

            text_rect = fitz.Rect(
                x,
                y + 6,
                x + INITIALS_BOX_WIDTH,
                y + FIELD_BOX_HEIGHT
            ) & page.rect

            if unicode_font_path:
                page.insert_textbox(
                    text_rect,
                    initials,
                    fontsize=INITIALS_FONT_SIZE,
                    fontfile=unicode_font_path,
                    fontname="F0-document-fields",
                    color=(0, 0, 0),
                    align=fitz.TEXT_ALIGN_CENTER
                )
            else:
                page.insert_textbox(
                    text_rect,
                    initials,
                    fontsize=INITIALS_FONT_SIZE,
                    fontname="helv",
                    color=(0, 0, 0),
                    align=fitz.TEXT_ALIGN_CENTER
                )

            continue

        # -----------------------------------
        # RECIPIENT DETAIL
        # -----------------------------------

        if field.field_type != "recipient":
            continue

        if field.recipient_field_id is None:
            continue

        recipient_field = recipient_fields_by_id.get(
            field.recipient_field_id
        )

        if not recipient_field:
            continue

        value = recipient_values.get(
            recipient_field.id
        )

        # Optional field without value
        if value is None:
            continue

        # -----------------------------------
        # CHECKBOX
        # -----------------------------------

        if recipient_field.field_type == "checkbox":

            checkbox_size = 12
            checkbox_text_gap = 6

            statement = str(
                recipient_field.label or ""
            ).strip()

            statement_font_size = (
                CHECKBOX_LABEL_FONT_SIZE
            )


            # -----------------------------------
            # Font used both for measuring
            # and rendering the statement
            # -----------------------------------

            if unicode_font_path:

                measure_font = fitz.Font(
                    fontfile=unicode_font_path
                )

            else:

                measure_font = fitz.Font(
                    fontname="helv"
                )


            # -----------------------------------
            # Maximum width of one text line
            # -----------------------------------

            reference_text = (
                "I confirm this box by clicking to it"
            )

            reference_width = (
                measure_font.text_length(
                    reference_text,
                    fontsize=statement_font_size
                )
                + 2
            )


            # Actual width of this statement.
            # Short statements should not reserve
            # unnecessary empty space.
            natural_statement_width = (
                measure_font.text_length(
                    statement,
                    fontsize=statement_font_size
                )
                + 2
            )


            statement_width = min(
                natural_statement_width,
                reference_width
            )


            # -----------------------------------
            # Respect page right edge
            # -----------------------------------

            page_right_margin = 12

            max_content_right = min(
                x + RECIPIENT_BOX_WIDTH,
                page.rect.width -
                page_right_margin
            )

            field_available_width = max(
                1,
                max_content_right - x
            )


            max_statement_width = max(
                1,
                field_available_width -
                checkbox_size -
                checkbox_text_gap
            )


            statement_width = min(
                statement_width,
                max_statement_width
            )


            # -----------------------------------
            # Center checkbox + text AS ONE GROUP
            # -----------------------------------

            group_width = (
                checkbox_size +
                checkbox_text_gap +
                statement_width
            )

            group_x = (
                x +
                max(
                    0,
                    (
                        field_available_width -
                        group_width
                    ) / 2
                )
            )


            checkbox_x = group_x

            checkbox_y = (
                y +
                (
                    FIELD_BOX_HEIGHT -
                    checkbox_size
                ) / 2
            )


            checkbox_rect = fitz.Rect(
                checkbox_x,
                checkbox_y,
                checkbox_x + checkbox_size,
                checkbox_y + checkbox_size
            ) & page.rect


            page.draw_rect(
                checkbox_rect,
                color=(0, 0, 0),
                width=1
            )


            # -----------------------------------
            # Centered check mark
            # -----------------------------------

            if value == "true":

                check_start = fitz.Point(
                    checkbox_x +
                    checkbox_size * 0.20,

                    checkbox_y +
                    checkbox_size * 0.56
                )

                check_mid = fitz.Point(
                    checkbox_x +
                    checkbox_size * 0.44,

                    checkbox_y +
                    checkbox_size * 0.78
                )

                check_end = fitz.Point(
                    checkbox_x +
                    checkbox_size * 0.82,

                    checkbox_y +
                    checkbox_size * 0.24
                )


                page.draw_line(
                    check_start,
                    check_mid,
                    color=(0, 0, 0),
                    width=1.4
                )

                page.draw_line(
                    check_mid,
                    check_end,
                    color=(0, 0, 0),
                    width=1.4
                )


            # -----------------------------------
            # Statement
            # -----------------------------------

            if statement:

                statement_x = (
                    checkbox_x +
                    checkbox_size +
                    checkbox_text_gap
                )


                line_height = (
                    (
                        measure_font.ascender -
                        measure_font.descender
                    )
                    *
                    statement_font_size
                )


                statement_top = (
                    checkbox_y +
                    (
                        checkbox_size -
                        line_height
                    ) / 2
                )


                statement_rect = fitz.Rect(
                    statement_x,
                    statement_top,
                    statement_x +
                    statement_width,
                    min(
                        statement_top + 80,
                        page.rect.height - 12
                    )
                ) & page.rect


                if unicode_font_path:

                    page.insert_textbox(
                        statement_rect,
                        statement,
                        fontsize=statement_font_size,
                        fontfile=unicode_font_path,
                        fontname="F0-document-fields",
                        color=(0, 0, 0),
                        align=fitz.TEXT_ALIGN_LEFT
                    )

                else:

                    page.insert_textbox(
                        statement_rect,
                        statement,
                        fontsize=statement_font_size,
                        fontname="helv",
                        color=(0, 0, 0),
                        align=fitz.TEXT_ALIGN_LEFT
                    )

            continue

        # -----------------------------------
        # TEXT / NUMBER / DATE
        # -----------------------------------

        text = str(value).strip()

        if not text:
            continue

        text_rect = fitz.Rect(
            x,
            y + 6,
            x + RECIPIENT_BOX_WIDTH,
            y + FIELD_BOX_HEIGHT
        ) & page.rect

        if unicode_font_path:
            page.insert_textbox(
                text_rect,
                text,
                fontsize=RECIPIENT_FONT_SIZE,
                fontfile=unicode_font_path,
                fontname="F0-document-fields",
                color=(0, 0, 0),
                align=fitz.TEXT_ALIGN_CENTER
            )
        else:
            page.insert_textbox(
                text_rect,
                text,
                fontsize=RECIPIENT_FONT_SIZE,
                fontname="helv",
                color=(0, 0, 0),
                align=fitz.TEXT_ALIGN_CENTER
            )

def _discard_staged_file(path: str) -> None:
    """Best-effort cleanup; never mask the original signing error."""
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError as exc:
        print(f"Failed to remove temporary signing file: {exc}", flush=True)


def _discard_old_document_version(path: str) -> None:
    """Only delete obsolete PDF versions from our managed uploads directory."""
    uploads = os.path.realpath(UPLOAD_DIR)
    resolved = os.path.realpath(path)
    if os.path.dirname(resolved) == uploads:
        _discard_staged_file(resolved)




def _signing_pdf_snapshot(document):
    """Detach only rendering inputs before offloading PyMuPDF work.

    Never pass a SQLAlchemy session, ORM model, or an open PyMuPDF document
    between the async route and its PDF-render worker thread.
    """
    from types import SimpleNamespace

    return SimpleNamespace(
        title=document.title,
        secure_token=document.secure_token,
        owner=SimpleNamespace(
            subscription_plan=(
                document.owner.subscription_plan if document.owner else None
            )
        ),
        signers=[
            SimpleNamespace(
                id=signer.id,
                name=signer.name,
                email=signer.email,
                signed_at=signer.signed_at,
                order_index=signer.order_index,
            )
            for signer in document.signers
        ],
        signature_fields=[
            SimpleNamespace(
                page=field.page,
                x=field.x,
                y=field.y,
                signer_id=field.signer_id,
            )
            for field in document.signature_fields
        ],
        pdf_fields=[
            SimpleNamespace(
                page=field.page,
                x=field.x,
                y=field.y,
                signer_id=field.signer_id,
                field_type=field.field_type,
                recipient_field_id=field.recipient_field_id,
            )
            for field in document.pdf_fields
        ],
        recipient_fields=[
            SimpleNamespace(
                id=field.id,
                label=field.label,
                field_type=field.field_type,
            )
            for field in document.recipient_fields
        ],
    )

def _render_multi_signer_step(
    original_pdf_path, sig_img_path, document, signer_id,
    signer_name, recipient_values, next_pdf_path,
):
    """Render one signer's changes and close PyMuPDF in the same worker."""
    pdf_doc = fitz.open(original_pdf_path)
    try:
        my_fields = [f for f in document.signature_fields if f.signer_id == signer_id]
        unicode_font_path = get_unicode_font_path()
        with Image.open(sig_img_path) as sig_img:
            img_w, img_h = sig_img.size
        img_aspect = img_w / img_h
        sig_image_xref = 0

        for field in my_fields:
            if 1 <= field.page <= len(pdf_doc):
                target_page = pdf_doc[field.page - 1]
                box_width, box_height = 160, 40

                signature_padding_x = 8
                signature_padding_y = 2
                inner_width = (
                    box_width -
                    signature_padding_x * 2
                )
                inner_height = (
                    box_height -
                    signature_padding_y * 2
                )
                box_x = field.x * target_page.rect.width
                box_y = field.y * target_page.rect.height
                inner_aspect = (
                    inner_width /
                    inner_height
                )
                if img_aspect > inner_aspect:
                    fit_w = inner_width
                    fit_h = (
                        inner_width /
                        img_aspect
                    )
                else:
                    fit_h = inner_height
                    fit_w = (
                        inner_height *
                        img_aspect
                    )

                offset_x = (
                    signature_padding_x +
                    (inner_width - fit_w) / 2
                )

                offset_y = (
                    signature_padding_y +
                    (inner_height - fit_h) / 2
                )

                sig_rect_inline = fitz.Rect(
                    box_x + offset_x, box_y + offset_y,
                    box_x + offset_x + fit_w, box_y + offset_y + fit_h
                ) & target_page.rect
                if sig_image_xref:
                    target_page.insert_image(sig_rect_inline, xref=sig_image_xref)
                else:
                    sig_image_xref = target_page.insert_image(
                        sig_rect_inline, filename=sig_img_path
                    )

                label_rect = fitz.Rect(box_x, box_y + box_height + 2, box_x + box_width, box_y + box_height + 18) & target_page.rect

                if unicode_font_path:
                    target_page.insert_textbox(label_rect, signer_name, fontsize=10, fontfile=unicode_font_path, fontname="F0-signer", color=(0.3, 0.3, 0.3), align=fitz.TEXT_ALIGN_CENTER)
                else:
                    target_page.insert_textbox(label_rect, signer_name, fontsize=10, fontname="helv", color=(0.3, 0.3, 0.3), align=fitz.TEXT_ALIGN_CENTER)

        stamp_document_pdf_fields(
            pdf_doc=pdf_doc,
            document=document,
            recipient_values=recipient_values,
            signer_name=signer_name,
            signer_id=signer_id
        )

        pdf_doc.save(next_pdf_path)
    finally:
        pdf_doc.close()


def _render_multi_signer_final_pdf(
    pdf_file_path, document, signer_ips, staged_signed_path, signed_file_path,
):
    """Create the final audit trail, seal, and publish entirely off-loop."""
    pdf_doc = fitz.open(pdf_file_path)
    try:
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
        if unicode_font_file:
            page.insert_font(fontname="UniversalFont", fontfile=unicode_font_file)
            font_name_to_use = "UniversalFont"
        else:
            font_name_to_use = "hebo"

        y = 150
        page.insert_text(fitz.Point(50, y), "Document Title:", fontsize=10, fontname=font_name_to_use, color=(0.3, 0.3, 0.3))
        page.insert_text(fitz.Point(170, y), str(document.title), fontsize=10, fontname=font_name_to_use, color=(0, 0, 0))
        y += 25
        page.insert_text(fitz.Point(50, y), "Document ID:", fontsize=10, fontname=font_name_to_use, color=(0.3, 0.3, 0.3))
        page.insert_text(fitz.Point(170, y), str(document.secure_token), fontsize=10, fontname=font_name_to_use, color=(0, 0, 0))
        y += 35

        audit_page_indices = [page.number]

        def add_audit_page():
            next_page = pdf_doc.new_page(width=595, height=842)
            next_page.draw_rect(fitz.Rect(30, 30, 565, 812), color=(0.9, 0.9, 0.9), width=1)
            next_page.insert_text(fitz.Point(50, 70), logo_text, fontsize=22, fontname="hebo", color=(0, 0, 0))
            next_page.insert_text(fitz.Point(50 + text_width, 70), ".", fontsize=22, fontname="hebo", color=(37/255, 99/255, 235/255))
            next_page.insert_text(fitz.Point(50, 100), "DIGITAL SIGNATURE AUDIT TRAIL (CONTINUED)", fontsize=13, fontname="hebo", color=(0.2, 0.2, 0.2))
            next_page.draw_line(fitz.Point(50, 115), fitz.Point(545, 115), color=(0.8, 0.8, 0.8), width=1)

            if unicode_font_file:
                next_page.insert_font(fontname="UniversalFont", fontfile=unicode_font_file)

            audit_page_indices.append(next_page.number)
            return next_page

        for idx, signer in enumerate(sorted(document.signers, key=lambda s: s.order_index), start=1):
            if y + 75 > 745:
                page = add_audit_page()
                y = 150

            page.insert_text(fitz.Point(50, y), f"Signer {idx}:", fontsize=10, fontname=font_name_to_use, color=(0.3, 0.3, 0.3))
            page.insert_text(fitz.Point(170, y), f"{signer.name} <{signer.email}>", fontsize=10, fontname=font_name_to_use, color=(0, 0, 0))
            y += 20

            page.insert_text(fitz.Point(50, y), "Signed At:", fontsize=10, fontname=font_name_to_use, color=(0.3, 0.3, 0.3))
            page.insert_text(fitz.Point(170, y), signer.signed_at.strftime("%Y-%m-%d %H:%M:%S UTC") if signer.signed_at else "-", fontsize=10, fontname=font_name_to_use, color=(0, 0, 0))
            y += 20

            page.insert_text(fitz.Point(50, y), "IP Address:", fontsize=10, fontname=font_name_to_use, color=(0.3, 0.3, 0.3))
            page.insert_text(fitz.Point(170, y), signer_ips.get(signer.email.lower().strip(), "Not recorded"), fontsize=10, fontname=font_name_to_use, color=(0, 0, 0))
            y += 30

        if y + 25 > 745:
            page = add_audit_page()
            y = 150

        page.insert_text(fitz.Point(50, y), "Status:", fontsize=10, fontname=font_name_to_use, color=(0.3, 0.3, 0.3))
        page.insert_text(fitz.Point(170, y), "ELECTRONICALLY SIGNED", fontsize=10, fontname=font_name_to_use, color=(0, 0, 0))


        for audit_index in audit_page_indices:
            pdf_doc[audit_index].insert_text(
                fitz.Point(50, 780),
                "Electronic signatures recorded by FastSign. Legal effect depends on applicable law.",
                fontsize=8, fontname="hebo", color=(0.5, 0.5, 0.5)
            )

        if not document.owner or document.owner.subscription_plan != "pro":
            watermark_text = "GENERATED VIA FASTSIGN FREE TRIAL - NOT FOR COMMERCIAL OR LEGAL USE."
            for i in range(len(pdf_doc)):
                p = pdf_doc[i]
                p.insert_text(fitz.Point(30, p.rect.height - 20), watermark_text, fontsize=10, fontname="hebo", color=(0.8, 0, 0))

        pdf_doc.save(staged_signed_path)
    finally:
        pdf_doc.close()

    # These operations are also blocking; keep them in the worker thread.
    apply_digital_seal(staged_signed_path)
    os.replace(staged_signed_path, signed_file_path)


def _render_single_signer_pdf(
    pdf_file_path, sig_img_path, document, signer_name, signer_email,
    signed_time_display, client_ip, secure_token, signature_paths,
    recipient_values, staged_signed_path,
):
    """Render PDF/audit data entirely within one PyMuPDF worker thread."""
    pdf_doc = fitz.open(pdf_file_path)
    try:
        with Image.open(sig_img_path) as sig_img:
            img_w, img_h = sig_img.size
        img_aspect = img_w / img_h
        unicode_font_path = get_unicode_font_path()
        sig_image_xref = 0

        for field in document.signature_fields:
            if 1 <= field.page <= len(pdf_doc):
                target_page = pdf_doc[field.page - 1]
                box_width, box_height = 160, 40

                signature_padding_x = 8
                signature_padding_y = 2
                inner_width = (
                    box_width -
                    signature_padding_x * 2
                )
                inner_height = (
                    box_height -
                    signature_padding_y * 2
                )
                box_x = field.x * target_page.rect.width
                box_y = field.y * target_page.rect.height

                inner_aspect = (
                    inner_width /
                    inner_height
                )

                if img_aspect > inner_aspect:
                    fit_w = inner_width
                    fit_h = (
                        inner_width /
                        img_aspect
                    )
                else:
                    fit_h = inner_height
                    fit_w = (
                        inner_height *
                        img_aspect
                    )

                offset_x = (
                    signature_padding_x +
                    (inner_width - fit_w) / 2
                )

                offset_y = (
                    signature_padding_y +
                    (inner_height - fit_h) / 2
                )

                sig_rect_inline = fitz.Rect(
                    box_x + offset_x, box_y + offset_y,
                    box_x + offset_x + fit_w, box_y + offset_y + fit_h
                ) & target_page.rect
                if sig_image_xref:
                    target_page.insert_image(sig_rect_inline, xref=sig_image_xref)
                else:
                    sig_image_xref = target_page.insert_image(
                        sig_rect_inline, filename=sig_img_path
                    )

                signer_label = signer_name or "Signed electronically"
                label_rect = fitz.Rect(box_x, box_y + box_height + 2, box_x + box_width, box_y + box_height + 18) & target_page.rect

                if unicode_font_path:
                    target_page.insert_textbox(
                        label_rect,
                        signer_label,
                        fontsize=10,
                        fontfile=unicode_font_path,
                        fontname="F0-signer",
                        color=(0.3, 0.3, 0.3),
                        align=fitz.TEXT_ALIGN_CENTER
                    )
                else:
                    target_page.insert_textbox(
                        label_rect,
                        signer_label,
                        fontsize=10,
                        fontname="helv",
                        color=(0.3, 0.3, 0.3),
                        align=fitz.TEXT_ALIGN_CENTER
                    )

        stamp_document_pdf_fields(
            pdf_doc=pdf_doc,
            document=document,
            recipient_values=recipient_values,
            signer_name=signer_name
        )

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
            ("Signed At (UTC):", signed_time_display),
            ("IP Address:", client_ip),
            ("Status:", "ELECTRONICALLY SIGNED")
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

        audit_sig_box_x = 50
        audit_sig_box_y = y + 55

        audit_sig_box_width, audit_sig_box_height = (
            get_dynamic_audit_signature_size(
                signature_paths
            )
        )

        audit_img_aspect = img_aspect
        audit_box_aspect = audit_sig_box_width / audit_sig_box_height

        if audit_img_aspect > audit_box_aspect:
            audit_fit_w = audit_sig_box_width
            audit_fit_h = audit_sig_box_width / audit_img_aspect
        else:
            audit_fit_h = audit_sig_box_height
            audit_fit_w = audit_sig_box_height * audit_img_aspect

        audit_offset_x = (
            audit_sig_box_width - audit_fit_w
        ) / 2

        audit_offset_y = (
            audit_sig_box_height - audit_fit_h
        ) / 2

        sig_rect = fitz.Rect(
            audit_sig_box_x + audit_offset_x,
            audit_sig_box_y + audit_offset_y,
            audit_sig_box_x + audit_offset_x + audit_fit_w,
            audit_sig_box_y + audit_offset_y + audit_fit_h
        )
        if sig_image_xref:
            page.insert_image(sig_rect, xref=sig_image_xref)
        else:
            sig_image_xref = page.insert_image(sig_rect, filename=sig_img_path)

        page.insert_text(
            fitz.Point(50, 780), 
            "Electronic signatures recorded by FastSign. Legal effect depends on applicable law.", 
            fontsize=8, fontname="hebo", color=(0.5, 0.5, 0.5)
        )

        if not document.owner or document.owner.subscription_plan != "pro":
            watermark_text = "GENERATED VIA FASTSIGN FREE TRIAL - NOT FOR COMMERCIAL OR LEGAL USE."

            for i in range(len(pdf_doc)):
                p = pdf_doc[i]
                p.insert_text(
                    fitz.Point(30, p.rect.height - 20),
                    watermark_text,
                    fontsize=10,
                    fontname="hebo",
                    color=(0.8, 0, 0)
                )

        pdf_doc.save(staged_signed_path)
    finally:
        pdf_doc.close()


async def sign_multi_signer_document(document: Document, signer_id: Optional[str], data: schemas.SignDocumentRequest, request: Request, db: Session):
    temporary_paths: set[str] = set()
    try:
        return await _sign_multi_signer_document_impl(
            document, signer_id, data, request, db, temporary_paths
        )
    except Exception:
        db.rollback()
        raise
    finally:
        for temporary_path in temporary_paths:
            _discard_staged_file(temporary_path)


async def _sign_multi_signer_document_impl(
    document: Document,
    signer_id: Optional[str],
    data: schemas.SignDocumentRequest,
    request: Request,
    db: Session,
    temporary_paths: set[str]
):
    if not signer_id:
        raise HTTPException(status_code=400, detail="Missing signer identifier")

    current_signer = next((s for s in document.signers if s.id == signer_id), None)
    if not current_signer:
        raise HTTPException(status_code=404, detail="Signer not found for this document")

    if current_signer.status == "signed":
        raise HTTPException(status_code=400, detail="You have already signed this document")

    if document.status == "signed":
        raise HTTPException(status_code=400, detail="Document is already fully signed")

    recipient_values = validate_recipient_field_values(
        document,
        data.recipient_field_values,
        current_signer.id
    )
    client_ip = _client_ip(request)

    signer_name = data.signer_name

    sig_img_path = await asyncio.to_thread(vectors_to_image, data.signature_data)
    temporary_paths.add(sig_img_path)
    original_pdf_path = document.file_url
    # The document lock and ORM state remain in this request. Only detached
    # rendering data crosses into the worker thread.
    original_pdf_path = document.file_url
    next_pdf_path = os.path.join(
        UPLOAD_DIR, f"step_{document.secure_token}_{uuid.uuid4().hex}.pdf"
    )
    temporary_paths.add(next_pdf_path)
    await asyncio.to_thread(
        _render_multi_signer_step,
        original_pdf_path,
        sig_img_path,
        _signing_pdf_snapshot(document),
        current_signer.id,
        signer_name,
        recipient_values,
        next_pdf_path,
    )
    document.file_url = next_pdf_path

    save_recipient_field_values(
        db,
        document,
        recipient_values,
        current_signer.id
    )

    current_signer.status = "signed"
    current_signer.name = signer_name
    current_signer.signed_at = datetime.now(timezone.utc)
    _add_document_activity(
        db, document, "electronic_signature_consent",
        current_signer.email,
        details=f"declaration=e-signing-v1; IP: {client_ip}"
    )
    _add_document_activity(
        db,
        document,
        "signed",
        current_signer.email,
        details=f"IP: {client_ip}"
    )

    all_signed = all(s.status == "signed" for s in document.signers)

    if not all_signed:
        db.commit()
        temporary_paths.discard(next_pdf_path)
        _discard_old_document_version(original_pdf_path)
        await notify_document_event(
            document.owner_id,
            document.secure_token,
            "signer_signed"
        )
        return {
            "message": "Your signature has been recorded. Waiting for other signers.",
            "all_signed": False
        }

    # Capture evidence before starting the PDF worker; no DB queries in worker.
    db.flush()
    signer_ips = {}
    for activity in db.query(DocumentActivity).filter(
        DocumentActivity.document_id == document.id,
        DocumentActivity.event_type == "signed"
    ).order_by(DocumentActivity.id.asc()).all():
        if activity.actor_email and activity.details and activity.details.startswith("IP: "):
            signer_ips[activity.actor_email.lower().strip()] = activity.details[4:]

    signed_filename = f"signed_{document.secure_token}_{uuid.uuid4().hex}.pdf"
    signed_file_path = os.path.join(SIGNED_DIR, signed_filename)
    staged_signed_path = os.path.join(SIGNED_DIR, f".{uuid.uuid4().hex}_{signed_filename}")
    temporary_paths.add(staged_signed_path)
    # The final file is uncommitted until the database transaction succeeds.
    temporary_paths.add(signed_file_path)
    await asyncio.to_thread(
        _render_multi_signer_final_pdf,
        document.file_url,
        _signing_pdf_snapshot(document),
        signer_ips,
        staged_signed_path,
        signed_file_path,
    )
    temporary_paths.discard(staged_signed_path)

    document.status = "signed"
    document.signed_file_url = signed_file_path
    document.signed_at = datetime.now(timezone.utc)

    cleanup_completed_document_fields(
        db,
        document
    )

    db.commit()
    temporary_paths.discard(next_pdf_path)
    temporary_paths.discard(signed_file_path)
    _discard_old_document_version(original_pdf_path)

    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "signer_signed"
    )
    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "completed"
    )

    download_url = (
        f"http://localhost:8000"
        f"/documents/view-signed/{document.secure_token}"
        f"?signer={current_signer.id}"
    )

    if (document.owner and document.owner.email_notifications and getattr(document.owner,"agreement_signed_notifications",True)):
        print(f"\n{'='*60}")
        print(f"📧 [SIMULATED EMAIL] SENT TO: {document.owner.email}")
        print(f"Subject: Agreement fully signed: {document.title}")
        print(f"Agreement: {document.title}")
        print(f"Link: {download_url}")
        print(f"{'='*60}\n")

    print(f"\n{'='*60}")
    print(f"🎉 [MULTI-SIGNER DOCUMENT FULLY SIGNED]")
    for idx, signer in enumerate(sorted(document.signers, key=lambda s: s.order_index), start=1):
        print(f"Signer {idx} ({signer.email}) IP: {signer_ips.get(signer.email.lower().strip(), 'Not recorded')}")
    print(f"🔗 Download Link: {download_url}")
    print(f"{'='*60}\n")

    return {"message": "Document fully signed!", "download_url": download_url, "all_signed": True}

@router.post("/sign/{secure_token}")
async def sign_document(
    secure_token: str, 
    data: schemas.SignDocumentRequest, 
    request: Request,
    response: Response,
    signer: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _raise_if_document_expired(document)

    if document.signers:
        signing_session = _get_signing_session(
            request,
            document,
            signer
        )

        if not signing_session:
            raise HTTPException(
                status_code=403,
                detail="Invalid or missing signing session"
            )

        return await sign_multi_signer_document(
            document,
            signer,
            data,
            request,
            db
        )
    
    if document.payment and not document.signer_email:
        raise HTTPException(
            status_code=409,
            detail="Send this payment agreement to a recipient before signing."
        )
    
    if document.signer_email:
        signing_session = _get_signing_session(
            request,
            document
        )

        if not signing_session:
            raise HTTPException(
                status_code=403,
                detail="Invalid or missing signing session"
            )

    if document.status == "signed":
        raise HTTPException(status_code=400, detail="Document is already signed")

    recipient_values = validate_recipient_field_values(
        document,
        data.recipient_field_values
    )

    client_ip = _client_ip(request)
    is_copy_link_signature = not bool(document.signer_email)

    signer_email = (document.signer_email or data.signer_email)
    signer_name = data.signer_name
    
    # Audit timestamps are evidence: never accept a client-supplied clock.
    signed_time_display = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    sig_img_path = await asyncio.to_thread(vectors_to_image, data.signature_data)

    signed_filename = f"signed_{document.secure_token}_{uuid.uuid4().hex}.pdf"
    signed_file_path = os.path.join(SIGNED_DIR, signed_filename)
    staged_signed_path = os.path.join(SIGNED_DIR, f".{uuid.uuid4().hex}_{signed_filename}")
    try:
        await asyncio.to_thread(
            _render_single_signer_pdf,
            document.file_url,
            sig_img_path,
            _signing_pdf_snapshot(document),
            signer_name,
            signer_email,
            signed_time_display,
            client_ip,
            secure_token,
            data.signature_data,
            recipient_values,
            staged_signed_path,
        )
        await asyncio.to_thread(apply_digital_seal, staged_signed_path)
        os.replace(staged_signed_path, signed_file_path)
    finally:
        _discard_staged_file(staged_signed_path)
        _discard_staged_file(sig_img_path)

    document.status = "signed"
    document.signed_file_url = signed_file_path
    document.signer_email = signer_email
    document.signed_at = datetime.now(timezone.utc)

    _add_document_activity(
        db, document, "electronic_signature_consent",
        signer_email,
        details=f"declaration=e-signing-v1; IP: {client_ip}"
    )
    _add_document_activity(
        db, document, "signed", signer_email, details=f"IP: {client_ip}"
    )

    cleanup_completed_document_fields(
        db,
        document
    )

    try:
        db.commit()
    except Exception:
        db.rollback()
        if os.path.exists(signed_file_path):
            os.remove(signed_file_path)
        raise

    if is_copy_link_signature:
        now = datetime.now(timezone.utc)
        session_token = jwt.encode({
            "type": "signing_session", "doc": secure_token,
            "sub": signer_email.lower().strip(), "signer": None,
            "iat": now, "exp": now + timedelta(hours=12)
        }, SECRET_KEY, algorithm=ALGORITHM)
        response.set_cookie(
            key=_signing_session_cookie_name(secure_token), value=session_token,
            httponly=True, secure=True, samesite="strict", path="/", max_age=12 * 60 * 60
        )
    
    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "signed"
    )

    download_url = (
        f"http://localhost:8000"
        f"/documents/view-signed/{secure_token}"
    )

    if (document.owner and document.owner.email_notifications and getattr(document.owner,"agreement_signed_notifications",True)):
        print(f"\n{'='*60}")
        print(f"📧 [SIMULATED EMAIL] SENT TO: {document.owner.email}")
        print(f"Subject: Agreement fully signed: {document.title}")
        print(f"Agreement: {document.title}")
        print(f"Link: {download_url}")
        print(f"{'='*60}\n")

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
    signer: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).first()

    if not document or not document.signed_file_url or not os.path.exists(document.signed_file_url):
        raise HTTPException(status_code=404, detail="Signed document not found.")

    is_authorized = _is_document_owner(
        request,
        document
    )

    if not is_authorized:
        if document.signers or document.signer_email:
            is_authorized = (
                _get_signing_session(
                    request,
                    document,
                    signer
                )
                is not None
            )
        else:
            is_authorized = True

    if not is_authorized:
        raise HTTPException(
            status_code=403,
            detail="Access Denied. You are not authorized to view this document."
        )

    encoded_title = quote(f"Signed_{document.title}.pdf")
    return FileResponse(
        document.signed_file_url, 
        media_type="application/pdf", 
        headers={
            "Content-Disposition": f"inline; filename*=utf-8''{encoded_title}",
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache"
        }
    )

@router.get("/{secure_token}/status")
async def get_document_status(secure_token: str, request: Request, signer: Optional[str] = None, db: Session = Depends(get_db)):

    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found or deleted")

    # Disable the original generic signing link
    # when the agreement has assigned signers.
    if document.signers and not signer:
        raise HTTPException(
            status_code=410,
            detail="This signing link is no longer active"
        )

    is_owner = _is_document_owner(
        request,
        document
    )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)

    if not is_owner:
        _raise_if_document_cancelled(document)
        _raise_if_document_declined(document)

        can_continue_payment = bool(
            document.status == "signed"
            and document.payment
            and document.payment.status
                in {
                    "unpaid",
                    "failed",
                    "processing"
                }
        )

        if not can_continue_payment:
            _raise_if_document_expired(document)

    if (
        not is_owner
        and (document.signers or document.signer_email)
        and _get_signing_session(
            request,
            document,
            signer
        ) is None
    ):
        raise HTTPException(
            status_code=403,
            detail="Access Denied. You are not authorized to view this document."
        )

    sender_name = document.owner.full_name if document.owner else "Secure Sender"
    sender_email = document.owner.email if document.owner else ""

    if document.signers:
        current_signer = next((s for s in document.signers if s.id == signer), None)

        if not is_owner and not current_signer:
            raise HTTPException(status_code=403, detail="Access Denied. You are not authorized to view this document.")

        if (
            not is_owner
            and current_signer
            and not _document_activity_exists(
                db,
                document,
                "opened",
                current_signer.email
            )
        ):
            document.is_viewed = True

            _add_document_activity(
                db,
                document,
                "opened",
                current_signer.email
            )

            db.commit()

            await notify_document_event(
                document.owner_id,
                document.secure_token,
                "opened"
            )
            
            if (document.owner and document.owner.email_notifications and getattr(document.owner,"agreement_opened_notifications",False)):
                document_url = (
                    f"http://localhost:8000"
                    f"/documents/view/{document.secure_token}"
                )

                print(f"\n{'='*60}")
                print(f"📧 [SIMULATED EMAIL] SENT TO: {document.owner.email}")
                print(f"Subject: Agreement opened: {document.title}")
                print(f"Recipient: {current_signer.email}")
                print(f"Agreement: {document.title}")
                print(f"Link: {document_url}")
                print(f"{'='*60}\n")

        recipient_fields = [
            {
                "id": field.id,
                "label": field.label,
                "field_type": field.field_type,
                "required": field.required
            }
            for field in sorted(
                document.recipient_fields,
                key=lambda f: f.order_index
            )
            if field.signer_id is None
            or (
                current_signer
                and field.signer_id == current_signer.id
            )
        ]

        return {
            "status": document.status,
            "title": document.title,
            "expires_on": (
                document.expires_on.isoformat()
                if document.expires_on else None
            ),
            "sender_name": sender_name,
            "sender_email": sender_email,
            "company_name": document.owner.company_name if document.owner else None,
            "company_logo_url": document.owner.company_logo_url if document.owner else None,
            "signer_email": current_signer.email if current_signer else None,
            "requires_verification": False,
            "is_multi_signer": True,
            "signer_status": current_signer.status if current_signer else None,
            "all_signed": document.status == "signed",
            "can_decline": (
                not is_owner
                and current_signer is not None
                and current_signer.status == "pending"
                and getattr(
                    document.owner,
                    "allow_recipient_decline",
                    True
                )
            ),
            "recipient_fields": recipient_fields
        }
    
    requires_verification = False

    if (
        not is_owner
        and not requires_verification
        and not _document_activity_exists(
            db,
            document,
            "opened",
            document.signer_email
        )
    ):
        document.is_viewed = True

        _add_document_activity(
            db,
            document,
            "opened",
            document.signer_email
        )

        db.commit()

        await notify_document_event(
            document.owner_id,
            document.secure_token,
            "opened"
        )
        
        if (document.owner and document.owner.email_notifications and getattr(document.owner,"agreement_opened_notifications",False)):
            document_url = (
                f"http://localhost:8000"
                f"/documents/view/{document.secure_token}"
            )

            print(f"\n{'='*60}")
            print(f"📧 [SIMULATED EMAIL] SENT TO: {document.owner.email}")
            print(f"Subject: Agreement opened: {document.title}")
            print(f"Recipient: {document.signer_email}")
            print(f"Agreement: {document.title}")
            print(f"Link: {document_url}")
            print(f"{'='*60}\n")

    recipient_fields = [
        {
            "id": field.id,
            "label": field.label,
            "field_type": field.field_type,
            "required": field.required
        }
        for field in sorted(
            document.recipient_fields,
            key=lambda f: f.order_index
        )
        if field.signer_id is None
    ]
    
    return {
        "status": document.status,
        "title": document.title,
        "expires_on": (
            document.expires_on.isoformat()
            if document.expires_on else None
        ),
        "sender_name": sender_name,
        "sender_email": sender_email,
        "company_name": document.owner.company_name if document.owner else None,
        "company_logo_url": document.owner.company_logo_url if document.owner else None,
        "signer_email": document.signer_email,
        "requires_verification": requires_verification,
        "is_multi_signer": False,
        "can_decline": (
            not is_owner
            and bool(document.signer_email)
            and getattr(
                document.owner,
                "allow_recipient_decline",
                True
            )
        ),
        "payment": (
            {
                "amount_cents":
                    document.payment.amount_cents,
                "currency":
                    document.payment.currency.upper(),
                "description":
                    document.payment.description,
                "status":
                    document.payment.status
            }
            if document.payment
            else None
        ),
        "recipient_fields": recipient_fields
    }

@router.get("/{secure_token}/activity")
def get_document_activity(
    secure_token: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    activities = (
        db.query(DocumentActivity)
        .filter(
            DocumentActivity.document_id == document.id
        )
        .order_by(
            DocumentActivity.created_at.desc(),
            DocumentActivity.id.desc()
        )
        .all()
    )

    return {
        "document_title": document.title,
        "activities": [
            {
                "id": activity.id,
                "event_type": activity.event_type,
                "actor_email": activity.actor_email,
                "details": activity.details,
                "created_at": activity.created_at
            }
            for activity in activities
        ]
    }

@router.put("/{secure_token}/rename")
async def rename_document(
    secure_token: str, 
    data: schemas.RenameDocumentRequest, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    _raise_if_document_expired(document)
    _require_document_editable(document)

    document.title = data.new_title.strip()
    db.commit()
    await notify_document_event(
        current_user.id,
        document.secure_token,
        "renamed"
    )
    return {"message": "Document renamed successfully"}

@router.put("/{secure_token}/expiration")
async def set_document_expiration(
    secure_token: str,
    data: schemas.SetDocumentExpirationRequest,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)

    mode = _expiration_change_mode(document)

    if mode == "locked":
        raise HTTPException(
            status_code=409,
            detail="Expiration can no longer be changed for this agreement."
        )

    today = datetime.now(timezone.utc).date()
    requested = data.expires_on
    previous = document.expires_on

    if requested is not None and requested < today:
        raise HTTPException(
            status_code=400,
            detail="Expiration date cannot be in the past."
        )

    if mode == "set" and (
        requested is None or requested <= today
    ):
        raise HTTPException(
            status_code=409,
            detail="Choose a future expiration date."
        )

    if mode == "extend" and (
        requested is None or requested <= previous
    ):
        raise HTTPException(
            status_code=409,
            detail="After sending, only a later expiration date is allowed."
        )

    if requested == previous:
        return {
            "message": "Expiration unchanged",
            "expires_on": (
                previous.isoformat() if previous else None
            )
        }

    shared = mode in {"set", "extend"}

    recipients = (
        _pending_expiration_recipients(document)
        if shared else []
    )

    if recipients:
        _reserve_emails_or_429(
            db,
            current_user,
            [
                {
                    "document_id": document.id,
                    "recipient_email": email,
                    "email_type": "expiration_update"
                }
                for email in recipients
            ]
        )

        # Quota reservation commits and releases the document lock.
        # Recheck the document before applying the change.
        db.refresh(document, with_for_update=True)

        if (
            _expiration_change_mode(document) != mode
            or document.expires_on != previous
        ):
            raise HTTPException(
                status_code=409,
                detail="Agreement changed. Please reload and try again."
            )

        db.expire(document, ["signers"])
        recipients = _pending_expiration_recipients(document)

    document.expires_on = requested

    before = (
        previous.isoformat()
        if previous else "No expiration"
    )

    after = (
        requested.isoformat()
        if requested else "No expiration"
    )

    _add_document_activity(
        db,
        document,
        "expiration_updated",
        current_user.email,
        details=f"From {before} to {after}"
    )

    for email in recipients:
        _add_document_activity(
            db,
            document,
            "expiration_notice_sent",
            email
        )

    db.commit()

    # Development-only email simulation.
    for email in recipients:
        print(
            "\n--- MOCK EMAIL (EXPIRATION UPDATE) ---",
            flush=True
        )
        print(f"To: {email}", flush=True)
        print(
            f"Subject: Signing deadline updated: {document.title}",
            flush=True
        )
        print(f"Previous deadline: {before}", flush=True)
        print(
            f"New deadline: {after} (23:59 UTC)",
            flush=True
        )
        print(
            "Open your original signing invitation link to sign.",
            flush=True
        )
        print("--------------------------------------\n", flush=True)

    await notify_document_event(
        current_user.id,
        document.secure_token,
        "expiration_updated"
    )

    return {
        "message": "Document expiration updated successfully",
        "expires_on": (
            requested.isoformat() if requested else None
        ),
        "recipients_notified": len(recipients)
    }

@router.put("/{secure_token}/cancel")
async def cancel_document(
    secure_token: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    if document.status == "signed":
        raise HTTPException(
            status_code=400,
            detail="A signed agreement cannot be cancelled"
        )

    if document.status == "cancelled":
        return {
            "message": "Agreement is already cancelled",
            "status": "cancelled"
        }

    if document.status == "declined":
        raise HTTPException(
            status_code=400,
            detail="A declined agreement cannot be cancelled"
        )

    document.status = "cancelled"

    db.commit()

    await notify_document_event(
        current_user.id,
        document.secure_token,
        "cancelled"
    )

    return {
        "message": "Agreement cancelled successfully",
        "status": "cancelled"
    }

@router.post("/{secure_token}/decline")
async def decline_document(
    secure_token: str,
    request: Request,
    signer: Optional[str] = Query(None),
    reason: Optional[str] = Body(None, embed=True),
    db: Session = Depends(get_db)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _raise_if_document_expired(document)

    if document.status == "signed":
        raise HTTPException(
            status_code=400,
            detail="A signed agreement cannot be declined"
        )

    if (
        not document.owner
        or not getattr(
            document.owner,
            "allow_recipient_decline",
            True
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Declining this agreement is disabled by the sender"
        )

    reason = (reason or "").strip() or None

    if reason and len(reason) > 500:
        raise HTTPException(
            status_code=400,
            detail="Decline reason must be 500 characters or fewer."
        )

    actor_email = None

    # Multi-signer agreement
    if document.signers:
        signing_session = _get_signing_session(
            request,
            document,
            signer
        )

        if not signing_session:
            raise HTTPException(
                status_code=403,
                detail="Invalid or missing signing session"
            )

        current_signer = next(
            (
                s
                for s in document.signers
                if s.id == signer
            ),
            None
        )

        if not current_signer:
            raise HTTPException(
                status_code=404,
                detail="Signer not found"
            )

        if current_signer.status == "signed":
            raise HTTPException(
                status_code=400,
                detail="A signer who has already signed cannot decline"
            )

        current_signer.status = "declined"
        actor_email = current_signer.email

    # Single assigned recipient
    elif document.signer_email:
        signing_session = _get_signing_session(
            request,
            document
        )

        if not signing_session:
            raise HTTPException(
                status_code=403,
                detail="Invalid or missing signing session"
            )

        actor_email = document.signer_email

    # Public Copy Link
    else:
        raise HTTPException(
            status_code=403,
            detail="Decline is only available to an assigned recipient"
        )

    document.status = "declined"

    _add_document_activity(
        db,
        document,
        "declined",
        actor_email,
        reason
    )

    db.commit()

    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "declined"
    )

    if (
        document.owner
        and document.owner.email_notifications
        and getattr(
            document.owner,
            "agreement_declined_notifications",
            True
        )
    ):
        print(f"\n{'='*60}")
        print(
            f"📧 [SIMULATED EMAIL] SENT TO: "
            f"{document.owner.email}"
        )
        print(
            f"Subject: Agreement declined: "
            f"{document.title}"
        )
        if reason:
            print(f"Reason: {reason}")

        print(f"Recipient: {actor_email}")
        print(f"Agreement: {document.title}")
        print(f"{'='*60}\n")

    return {
        "message": "Agreement declined successfully",
        "status": "declined"
    }

def _protect_payment_before_document_delete(document: Document):
    payment = document.payment

    if not payment or payment.status == "paid" or not payment.stripe_checkout_session_id:
        return

    try:
        session = stripe.checkout.Session.retrieve(
            payment.stripe_checkout_session_id,
            stripe_account=payment.stripe_connected_account_id
        )

        if session.payment_status == "paid" or session.status == "complete":
            raise HTTPException(
                status_code=409,
                detail="Payment completed or processing. Refresh its status before deleting."
            )

        if session.status == "open":
            stripe.checkout.Session.expire(
                session.id,
                stripe_account=payment.stripe_connected_account_id
            )

    except stripe.error.StripeError as exc:
        raise HTTPException(
            status_code=502,
            detail=exc.user_message or "Could not close the Stripe checkout."
        )
    
@router.delete("/{secure_token}")
async def delete_document(
    secure_token: str, 
    db: Session = Depends(get_db), 
    current_user = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
        
    _protect_payment_before_document_delete(document)

    document.is_deleted = True
    document.deleted_at = datetime.now(timezone.utc)
    db.commit()

    await notify_document_event(
        current_user.id,
        document.secure_token,
        "deleted"
    )
    return {"message": "Document moved to trash (will be permanently deleted in 7 days)"}

@router.get("/trash")
def get_trash(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    deleted_docs = db.query(Document).filter(
        Document.owner_id == current_user.id,
        Document.is_deleted == True,
        Document.deleted_at > datetime.now(timezone.utc) - timedelta(days=7)
    ).order_by(Document.deleted_at.desc()).all()

    return [
        {
            "secure_token": doc.secure_token,
            "title": doc.title,
            "status": doc.status,
            "deleted_at": doc.deleted_at.isoformat() if doc.deleted_at else None
        }
        for doc in deleted_docs
    ]

@router.put("/{secure_token}/restore")
async def restore_document(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == True
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found in trash.")

    if document.deleted_at and document.deleted_at <= datetime.now(timezone.utc) - timedelta(days=7):
        raise HTTPException(status_code=410, detail="Document can no longer be restored.")

    document.is_deleted = False
    document.deleted_at = None
    db.commit()

    await notify_document_event(
        current_user.id,
        document.secure_token,
        "restored"
    )

    return {"message": "Document restored successfully."}

@router.post("/{secure_token}/send-reminder")
async def send_reminder_now(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    if document.status == "signed":
        raise HTTPException(
            status_code=400,
            detail="Document is already signed"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _raise_if_document_expired(document)

    if document.signers:
        pending_signers = [s for s in document.signers if s.status == "pending" and not s.reminder_sent]
        already_sent = [s for s in document.signers if s.status == "pending" and s.reminder_sent]

        if not pending_signers and already_sent:
            raise HTTPException(status_code=400, detail="A reminder has already been sent to all pending signers")
        if not pending_signers:
            raise HTTPException(status_code=400, detail="All signers have already signed")
        
        _reserve_emails_or_429(
            db,
            current_user,
            [
                {
                    "document_id": document.id,
                    "recipient_email": signer.email,
                    "email_type": "reminder"
                }
                for signer in pending_signers
            ]
        )
        for signer in pending_signers:
            send_multi_signer_reminder_email(signer.email, document.title, document.secure_token, signer.id)

            signer.reminder_sent = True

            _add_document_activity(
                db,
                document,
                "reminder_sent",
                signer.email
            )

        db.commit()

        await notify_document_event(
            document.owner_id,
            document.secure_token,
            "reminder_sent"
        )

        return {
            "message": f"Reminder sent to {len(pending_signers)} signer(s)"
        }

    if not document.signer_email:
        raise HTTPException(status_code=400, detail="No recipient set for this document")

    if document.reminder_sent:
        raise HTTPException(status_code=400, detail="A reminder has already been sent to this client")

    _reserve_emails_or_429(
        db,
        current_user,
        [{
            "document_id": document.id,
            "recipient_email": document.signer_email,
            "email_type": "reminder"
        }]
    )
    send_reminder_email(document.signer_email, document.title, document.secure_token)
    document.reminder_sent = True

    _add_document_activity(
        db,
        document,
        "reminder_sent",
        document.signer_email
    )

    db.commit()

    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "reminder_sent"
    )

    return {"message": "Reminder sent"}

@router.post("/{secure_token}/resend-invitation")
async def resend_invitation_email(
    request: Request,
    secure_token: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    if document.status == "signed":
        raise HTTPException(
            status_code=400,
            detail="Document is already signed"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _raise_if_document_expired(document)

    # Single-recipient resend only for now.
    if document.signers:
        raise HTTPException(
            status_code=400,
            detail="Resend invitations for multi-signer agreements from Manage Signers."
        )

    if not document.signer_email:
        raise HTTPException(
            status_code=400,
            detail="No recipient set for this document"
        )

    now = datetime.now(timezone.utc)

    _reserve_emails_or_429(
        db,
        current_user,
        [{
            "document_id": document.id,
            "recipient_email": document.signer_email,
            "email_type": "resend"
        }]
    )
    
    magic_token = create_signing_magic_token(
        document.signer_email,
        document.secure_token
    )

    magic_link = (
        f"{FRONTEND_URL}/sign.html"
        f"?token={document.secure_token}"
        f"#magic={magic_token}"
    )

    print(f"\n{'='*60}")
    print(f"📧 [SIMULATED EMAIL - RESEND] SENT TO: {document.signer_email}")
    print(f"Subject: {current_user.full_name} sent you a document to sign")
    print(f"Link: {magic_link}")
    if document.expires_on:
        print(
            f"Signing deadline: {document.expires_on.isoformat()} "
            "(23:59 UTC)"
        )
    print(f"{'='*60}\n")

    document.email_sent_at = now

    # A resend starts a fresh reminder cycle.
    document.reminder_sent = False

    client_ip = _client_ip(request)

    db.add(
        ActivityLog(
            user_id=current_user.id,
            action="RESEND_EMAIL",
            details=(
                f"Resent document '{document.title}' "
                f"to {document.signer_email}"
            ),
            ip_address=client_ip
        )
    )

    _add_document_activity(
        db,
        document,
        "invitation_resent",
        document.signer_email
    )

    db.commit()

    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "invitation_resent"
    )

    return {
        "message": f"Invitation resent to {document.signer_email}"
    }

@router.delete("/{secure_token}/permanent")
async def permanently_delete_document(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == True
    ).with_for_update().first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found in trash.")
    
    _protect_payment_before_document_delete(document)

    # Never delete a PDF before the database has committed its deletion.
    file_paths_to_delete = (document.file_url, document.signed_file_url)
    enqueue_file_deletions(db, file_paths_to_delete)

    db.query(DocumentPdfField).filter(DocumentPdfField.document_id == document.id).delete(synchronize_session=False)
    
    # Delete saved recipient field values first
    db.query(DocumentRecipientFieldValue).filter(DocumentRecipientFieldValue.document_id == document.id).delete(synchronize_session=False)
    
    # Delete recipient field definitions
    db.query(DocumentRecipientField).filter(DocumentRecipientField.document_id == document.id).delete(synchronize_session=False)

    db.delete(document)
    db.commit()
    remove_files_best_effort(file_paths_to_delete)

    return {"message": "Document permanently deleted."}

@router.get("/{secure_token}/page-count")
def get_document_page_count(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(Document.secure_token == secure_token, Document.owner_id == current_user.id, Document.is_deleted == False).first()
    if not document or not os.path.exists(document.file_url):
        raise HTTPException(status_code=404, detail="Document not found")
    return {"page_count": pdf_page_count(document.file_url)}


@router.get("/{secure_token}/preview-image")
def get_document_preview_image(secure_token: str, page: int = 1, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(Document.secure_token == secure_token, Document.owner_id == current_user.id, Document.is_deleted == False).first()
    if not document or not os.path.exists(document.file_url):
        raise HTTPException(status_code=404, detail="Document not found")
    try:
        image_bytes = render_pdf_preview(document.file_url, page)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid page number") from exc
    return Response(content=image_bytes, media_type="image/png")


@router.get("/{secure_token}/signature-positions")
def get_document_signature_positions(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(Document.secure_token == secure_token, Document.owner_id == current_user.id, Document.is_deleted == False).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return [{"page": f.page, "x": f.x, "y": f.y, "signer_id": f.signer_id} for f in document.signature_fields]


@router.put("/{secure_token}/signature-positions")
async def set_document_signature_positions(secure_token: str, data: schemas.SetSignaturePositionsRequest, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(Document.secure_token == secure_token, Document.owner_id == current_user.id, Document.is_deleted == False).with_for_update().first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _require_document_editable(document)

    require_existing_pdf_pages(document.file_url, (pos.page for pos in data.positions))
    valid_signer_ids = {s.id for s in document.signers}

    for pos in data.positions:
        if pos.page < 1:
            raise HTTPException(status_code=400, detail="Invalid page number")
        if not (0 <= pos.x <= 1) or not (0 <= pos.y <= 1):
            raise HTTPException(status_code=400, detail="Coordinates must be between 0 and 1")
        if pos.signer_id and pos.signer_id not in valid_signer_ids:
            raise HTTPException(status_code=400, detail="Invalid signer_id for this document")

    db.query(DocumentSignatureField).filter(DocumentSignatureField.document_id == document.id).delete()

    for pos in data.positions:
        db.add(DocumentSignatureField(document_id=document.id, page=pos.page, x=pos.x, y=pos.y, signer_id=pos.signer_id))

    db.commit()
    return {"message": "Signature positions saved", "count": len(data.positions)}

@router.get("/{secure_token}/recipient-fields")
def get_document_recipient_fields(
    secure_token: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    fields = sorted(
        document.recipient_fields,
        key=lambda field: field.order_index
    )

    return [
        {
            "id": field.id,
            "label": field.label,
            "field_type": field.field_type,
            "required": field.required,
            "signer_id": field.signer_id,
            "order_index": field.order_index
        }
        for field in fields
    ]

@router.put("/{secure_token}/recipient-fields")
async def set_document_recipient_fields(
    secure_token: str,
    data: schemas.SetRecipientFieldsRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _require_document_editable(document)

    valid_signer_ids = {
        signer.id
        for signer in document.signers
    }

    existing_fields = list(document.recipient_fields)

    existing_by_id = {
        field.id: field
        for field in existing_fields
    }

    existing_by_label = {
        field.label.strip().casefold(): field
        for field in existing_fields
    }

    seen_ids = set()
    seen_labels = set()
    saved_fields = []

    for index, item in enumerate(data.fields):

        if (
            item.signer_id
            and item.signer_id not in valid_signer_ids
        ):
            raise HTTPException(
                status_code=400,
                detail="Invalid signer_id for this document"
            )

        normalized_label = item.label.strip().casefold()

        if normalized_label in seen_labels:
            raise HTTPException(
                status_code=400,
                detail="Duplicate recipient field label"
            )

        seen_labels.add(normalized_label)

        field = None

        # Existing field explicitly sent by ID
        if item.id is not None:
            field = existing_by_id.get(item.id)

            if not field:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid recipient field id"
                )

        # Backwards-compatible fallback:
        # if frontend does not send ID yet, reuse by label
        else:
            candidate = existing_by_label.get(normalized_label)

            if (
                candidate
                and candidate.id not in seen_ids
            ):
                field = candidate

        # Brand new field
        if field is None:
            field = DocumentRecipientField(
                document_id=document.id
            )

            db.add(field)

        field.signer_id = item.signer_id
        field.label = item.label
        field.field_type = item.field_type
        field.required = item.required
        field.order_index = index

        # We need the ID immediately for new rows
        db.flush()

        seen_ids.add(field.id)
        saved_fields.append(field)

    # Fields removed by the owner
    removed_ids = [
        field.id
        for field in existing_fields
        if field.id not in seen_ids
    ]

    if removed_ids:

        # Remove PDF placements that pointed to them
        db.query(DocumentPdfField).filter(
            DocumentPdfField.document_id == document.id,
            DocumentPdfField.recipient_field_id.in_(removed_ids)
        ).delete(
            synchronize_session=False
        )

        # Remove any previously submitted values
        db.query(DocumentRecipientFieldValue).filter(
            DocumentRecipientFieldValue.document_id == document.id,
            DocumentRecipientFieldValue.field_id.in_(removed_ids)
        ).delete(
            synchronize_session=False
        )

        # Finally remove field definitions
        db.query(DocumentRecipientField).filter(
            DocumentRecipientField.document_id == document.id,
            DocumentRecipientField.id.in_(removed_ids)
        ).delete(
            synchronize_session=False
        )

    db.commit()

    fields = sorted(
        saved_fields,
        key=lambda field: field.order_index
    )

    return {
        "message": "Recipient fields saved",
        "count": len(fields),
        "fields": [
            {
                "id": field.id,
                "label": field.label,
                "field_type": field.field_type,
                "required": field.required,
                "signer_id": field.signer_id,
                "order_index": field.order_index
            }
            for field in fields
        ]
    }

@router.get("/{secure_token}/document-fields")
def get_document_pdf_fields(
    secure_token: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    recipient_by_id = {
        field.id: field
        for field in document.recipient_fields
    }

    return [
        {
            "id": field.id,
            "page": field.page,
            "x": field.x,
            "y": field.y,
            "field_type": field.field_type,
            "recipient_field_id": field.recipient_field_id,
            "recipient_field_label": (
                recipient_by_id[field.recipient_field_id].label
                if field.recipient_field_id in recipient_by_id
                else None
            ),
            "signer_id": field.signer_id
        }
        for field in document.pdf_fields
    ]

@router.put("/{secure_token}/document-fields")
async def set_document_pdf_fields(
    secure_token: str,
    data: schemas.SetPdfFieldsRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _require_document_editable(document)

    valid_signer_ids = {
        signer.id
        for signer in document.signers
    }

    recipient_by_id = {
        field.id: field
        for field in document.recipient_fields
    }

    recipient_by_label = {
        field.label.strip().casefold(): field
        for field in document.recipient_fields
    }

    require_existing_pdf_pages(document.file_url, (item.page for item in data.fields))
    resolved = []

    for item in data.fields:

        if item.page < 1:
            raise HTTPException(
                status_code=400,
                detail="Invalid page number"
            )

        if (
            not 0 <= item.x <= 1
            or not 0 <= item.y <= 1
        ):
            raise HTTPException(
                status_code=400,
                detail="Coordinates must be between 0 and 1"
            )

        if (
            item.signer_id
            and item.signer_id not in valid_signer_ids
        ):
            raise HTTPException(
                status_code=400,
                detail="Invalid signer_id for this document"
            )

        recipient_field = None

        if item.field_type == "recipient":

            if item.recipient_field_id is not None:
                recipient_field = recipient_by_id.get(
                    item.recipient_field_id
                )

            elif item.recipient_field_label:
                recipient_field = recipient_by_label.get(
                    item.recipient_field_label
                    .strip()
                    .casefold()
                )

            if not recipient_field:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid recipient field for document placement"
                )

            # A recipient field assigned to signer A
            # cannot be placed for signer B.
            if (
                recipient_field.signer_id
                and recipient_field.signer_id != item.signer_id
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Recipient field is assigned to a different signer"
                )

        resolved.append(
            (
                item,
                recipient_field
            )
        )

    # Re-save placements as one complete configuration
    db.query(DocumentPdfField).filter(
        DocumentPdfField.document_id == document.id
    ).delete(
        synchronize_session=False
    )

    for item, recipient_field in resolved:

        db.add(
            DocumentPdfField(
                document_id=document.id,
                signer_id=item.signer_id,
                field_type=item.field_type,
                recipient_field_id=(
                    recipient_field.id
                    if recipient_field
                    else None
                ),
                page=item.page,
                x=item.x,
                y=item.y
            )
        )

    db.commit()

    return {
        "message": "Document fields saved",
        "count": len(resolved)
    }

@router.get("/{secure_token}/signers")
def get_document_signers(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    signers_sorted = sorted(document.signers, key=lambda s: s.order_index)
    return [{
        "id": s.id, "email": s.email, "name": s.name,
        "status": s.status, "signed_at": s.signed_at.isoformat() if s.signed_at else None,
        "reminder_sent": s.reminder_sent,
        "invited_at": s.invited_at.isoformat() if s.invited_at else None
    } for s in signers_sorted]


@router.post("/{secure_token}/signers")
async def add_document_signers(secure_token: str, data: schemas.AddSignersRequest, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)

    if document.status == "signed":
        raise HTTPException(status_code=400, detail="Cannot add signers to an already-signed document")

    _require_document_editable(document)

    if document.payment:
        raise HTTPException(status_code=400, detail=(
                "Remove the payment request before "
                "switching this agreement to "
                "multiple signers."
            )
        )

    if document.signer_email:
        raise HTTPException(status_code=400, detail="This document was already sent to a single recipient via email. Multiple signers can't be added to the same document.")

    MAX_SIGNERS = 10
    if len(document.signers) + len(data.signers) > MAX_SIGNERS:
        remaining = MAX_SIGNERS - len(document.signers)
        raise HTTPException(
            status_code=400,
            detail=f"This document already has {len(document.signers)} signer(s). Maximum is {MAX_SIGNERS} — you can add {max(remaining, 0)} more."
        )

    existing_emails = {s.email.lower() for s in document.signers}
    current_max_order = max([s.order_index for s in document.signers], default=-1)

    new_signers = []
    for offset, signer_input in enumerate(data.signers):
        if signer_input.email.lower() in existing_emails:
            raise HTTPException(status_code=400, detail=f"{signer_input.email} is already a signer on this document")
        signer = DocumentSigner(
            document_id=document.id,
            email=signer_input.email,
            name=signer_input.name,
            order_index=current_max_order + 1 + offset
        )
        db.add(signer)
        new_signers.append(signer)
        existing_emails.add(signer_input.email.lower())

    db.commit()
    for s in new_signers:
        db.refresh(s)

    return [{"id": s.id, "email": s.email, "name": s.name, "status": s.status} for s in new_signers]


@router.delete("/{secure_token}/signers/{signer_id}")
async def remove_document_signer(secure_token: str, signer_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _require_document_editable(document)

    signer = db.query(DocumentSigner).filter(DocumentSigner.id == signer_id, DocumentSigner.document_id == document.id).first()
    if not signer:
        raise HTTPException(status_code=404, detail="Signer not found")

    if signer.status == "signed":
        raise HTTPException(status_code=400, detail="Cannot remove a signer who has already signed")

    db.query(DocumentSignatureField).filter(
        DocumentSignatureField.document_id == document.id,
        DocumentSignatureField.signer_id == signer_id
    ).delete(synchronize_session=False)
    db.query(DocumentPdfField).filter(
        DocumentPdfField.document_id == document.id,
        DocumentPdfField.signer_id == signer_id
    ).delete(synchronize_session=False)
    db.delete(signer)
    db.commit()

    return {"message": "Signer removed"}


@router.post("/{secure_token}/send-to-signers")
async def send_to_signers(secure_token: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    document = db.query(Document).filter(
        Document.secure_token == secure_token,
        Document.owner_id == current_user.id,
        Document.is_deleted == False
    ).with_for_update().first()

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    _raise_if_document_cancelled(document)
    _raise_if_document_declined(document)
    _raise_if_document_expired(document)

    if document.status == "signed":
        raise HTTPException(
            status_code=400,
            detail="Cannot send invitations for a completed agreement"
        )

    if len(document.signers) < 2:
        raise HTTPException(status_code=400, detail="Add at least 2 signers before sending")

    unassigned = [s for s in document.signers if not any(f.signer_id == s.id for f in document.signature_fields)]
    if unassigned:
        raise HTTPException(status_code=400, detail="Every signer needs at least one signature spot before sending")

    new_signers = [s for s in document.signers if s.invited_at is None]

    if len(new_signers) != len(document.signers):
        raise HTTPException(
            status_code=409,
            detail="Invitations have already been sent for this agreement."
        )

    _reserve_emails_or_429(
        db,
        current_user,
        [
            {
                "document_id": document.id,
                "recipient_email": signer.email,
                "email_type": "invitation"
            }
            for signer in new_signers
        ]
    )
    # Recheck after the reservation's commit (which releases the row lock).
    db.refresh(document, with_for_update=True)
    _require_document_editable(document)
    if len(document.signers) < 2 or document.signer_email:
        raise HTTPException(status_code=409, detail="Agreement signers changed")
    new_signers = [s for s in document.signers if s.invited_at is None]
    for signer in new_signers:
        magic_token = create_signing_magic_token(
            signer.email,
            document.secure_token,
            signer.id
        )

        sign_url = (
            f"{FRONTEND_URL}/sign.html"
            f"?token={document.secure_token}"
            f"&signer={signer.id}"
            f"#magic={magic_token}"
        )

        print(f"\n--- MOCK EMAIL (MULTI-SIGNER INVITE) ---", flush=True)
        print(f"To: {signer.email}", flush=True)
        print(f"Subject: Please sign: {document.title}", flush=True)
        print(f"Link: {sign_url}", flush=True)
        if document.expires_on:
            print(
                f"Signing deadline: {document.expires_on.isoformat()} "
                "(23:59 UTC)",
                flush=True
            )
        print(f"-----------------------------------------\n", flush=True)

        signer.invited_at = datetime.now(timezone.utc)

        _add_document_activity(
            db,
            document,
            "sent",
            signer.email
        )

    db.commit()

    await notify_document_event(
        document.owner_id,
        document.secure_token,
        "sent"
    )

    return {
        "message": f"Invitations sent to {len(new_signers)} signer(s)."
    }