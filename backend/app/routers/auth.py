from datetime import timedelta, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response, File, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import func, and_, or_
from pydantic import BaseModel, Field
from urllib.parse import urlsplit
from app.services.file_storage import enqueue_file_deletions
from app.services.security_alerts import (record_event, warn_repeated_failures, recognize_login_device, DEVICE_COOKIE)
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from jose import jwt, JWTError, ExpiredSignatureError
import httpx, os, stripe, uuid, re, json
from io import BytesIO
from pathlib import Path
from PIL import Image, UnidentifiedImageError
from disposable_email_domains import blocklist
from app.db import models
from app.db.database import get_db
from app.schemas import auth as schemas
from app.core.config import settings
from app.core.security import (
    limiter, verify_password, hash_password,
    create_access_token, get_current_user,normalize_email,
    DUMMY_PASSWORD_HASH, SESSION_ABSOLUTE_CAP_DAYS
)
from app.core.admin_security import is_admin_user, verify_totp_once, issue_admin_session
from app.services.auth_abuse import (
    AuthLimitExceeded,
    reserve_auth_action,
    clear_auth_events
)
from app.services.email_abuse import (
    OutboundEmailLimitExceeded,
    reserve_outbound_emails
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])

class LogoutAllRequest(BaseModel):
    current_password: str


class DeleteAccountRequest(BaseModel):
    current_password: str

class PrivacyExportRequest(BaseModel):
    current_password: str

def _reserve_auth_or_429(
    db: Session,
    subject: str,
    event_type: str
):
    try:
        reserve_auth_action(
            db,
            subject,
            event_type
        )

    except AuthLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={
                "Retry-After":
                    str(exc.retry_after)
            }
        )

def _reserve_auth_email_or_429(
    db: Session,
    user: models.User,
    email_type: str
):
    try:
        reserve_outbound_emails(
            db,
            user.id,
            [{
                "document_id": None,
                "recipient_email": user.email,
                "email_type": email_type
            }]
        )

    except OutboundEmailLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc)
        )

def _registration_response(
    email: str
):
    return {
        "message": (
            "If verification is required, "
            "instructions will be sent."
        ),
        "pending_email": email
    }

@router.post("/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("3/hour")
async def register_user(request: Request, user: schemas.UserCreate, db: Session = Depends(get_db)):
    email = normalize_email(user.email)
    domain = email.split("@")[-1]
    if domain in blocklist:
        raise HTTPException(status_code=400, detail="Please use a valid email address (Gmail, Outlook, or a work email).")

    if settings.RECAPTCHA_SECRET_KEY:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                captcha_response = await client.post(
                    "https://www.google.com/recaptcha/api/siteverify",
                    data={
                        "secret": settings.RECAPTCHA_SECRET_KEY,
                        "response": user.recaptcha_token
                    }
                )
            captcha_response.raise_for_status()
            result = captcha_response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(status_code=503, detail="Security verification is temporarily unavailable.")

        expected_hostname = urlsplit(settings.FRONTEND_URL).hostname

        if (
            not isinstance(result, dict)
            or result.get("success") is not True
            or result.get("score", 0) < 0.5
            or result.get("action") != "register"
            or result.get("hostname") != expected_hostname
        ):
            raise HTTPException(status_code=400, detail="Security verification failed.")
    
    _reserve_auth_or_429(
        db,
        email,
        "register_request"
    )
    
    existing_user = (db.query(models.User).filter(func.lower(models.User.email) == email).first())

    if existing_user:
        return _registration_response(email)

    hashed_pwd = hash_password(user.password)

    new_user = models.User(full_name=user.full_name.strip(), email=email, hashed_password=hashed_pwd)
    db.add(new_user)
    try:
        db.commit()

    except IntegrityError:
        db.rollback()

        return _registration_response(
            email
        )
    db.refresh(new_user)

    client_ip = request.client.host if request.client else "Unknown IP"
    new_log = models.ActivityLog(user_id=new_user.id, action="REGISTER", details="Account created", ip_address=client_ip)
    db.add(new_log)
    db.commit()

    _reserve_auth_email_or_429(
        db,
        new_user,
        "verification"
    )
    
    verification_token = create_access_token(data={"sub": new_user.email, "type": "verify_email"}, expires_delta=timedelta(minutes=30))
    verify_url = f"{settings.BACKEND_URL}/api/auth/verify?token={verification_token}"

    print(f"\n--- MOCK EMAIL (REGISTER) ---", flush=True)
    print(f"To: {new_user.email}", flush=True)
    print(f"Subject: Verify your FastSign account", flush=True)
    print(f"Link: {verify_url}", flush=True)
    print(f"-----------------------------\n", flush=True)

    return _registration_response(email)

@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, response: Response, user_credentials: schemas.UserLogin, db: Session = Depends(get_db)):
    email = normalize_email(user_credentials.email)
    user = (db.query(models.User).filter(func.lower(models.User.email) == email).first())
    password_hash = (user.hashed_password if user else DUMMY_PASSWORD_HASH)

    password_valid = verify_password(
        user_credentials.password,
        password_hash
    )

    if not user or not password_valid:
        _reserve_auth_or_429(
            db,
            email,
            "login_failure"
        )
        if user and user.is_verified:
            warn_repeated_failures(db, user, request, email)

        raise HTTPException(
            status_code=401,
            detail="Invalid email or password."
        )

    if not user.is_verified:
        raise HTTPException(
            status_code=403,
            detail=(
                "Please verify your email to log in. "
                "Check your inbox."
            )
        )

    clear_auth_events(db, email, "login_failure")

    access_token = create_access_token(data={"sub": user.email, "type": "session", "sv": user.session_version or 0}, expires_delta=timedelta(days=7))

    client_ip = request.client.host if request.client else "Unknown IP"
    new_log = models.ActivityLog(user_id=user.id, action="LOGIN", details="User logged in", ip_address=client_ip)
    db.add(new_log)

    user.last_login = datetime.now(timezone.utc)
    db.commit()

    response.set_cookie(key="fastsign_token", value=access_token, httponly=True, secure=True, samesite="strict", max_age=SESSION_ABSOLUTE_CAP_DAYS * 24 * 60 * 60)
    recognize_login_device(db, user, request, response)

    return {"message": "Login successful", "full_name": user.full_name}

class AdminUnlockRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(pattern=r"^\d{6}$")

@router.post("/admin-unlock")
@limiter.limit("5/minute")
def admin_unlock(request: Request, response: Response, body: AdminUnlockRequest,
                 db: Session = Depends(get_db),
                 current_user: models.User = Depends(get_current_user)):
    if not is_admin_user(current_user):
        raise HTTPException(status_code=403, detail="Admins only")

    if not settings.SUPER_ADMIN_TOTP_SECRET:
        raise HTTPException(status_code=503, detail="Administrator MFA is not configured")

    _reserve_auth_or_429(db, current_user.email, "admin_unlock_attempt")

    if not verify_password(body.password, current_user.hashed_password) or not verify_totp_once(current_user, body.code):
        db.add(models.AdminAuditEvent(
            admin_user_id=current_user.id, event_type="admin_unlock_failed",
            details="Administrator verification rejected",
            ip_address=request.client.host if request.client else None
        ))
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid administrator verification")

    issue_admin_session(request, response, current_user)
    db.add(models.AdminAuditEvent(
        admin_user_id=current_user.id, event_type="admin_unlock_success",
        details="Administrator MFA verification succeeded",
        ip_address=request.client.host if request.client else None
    ))
    db.commit()
    return {"ok": True}

@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("fastsign_token", httponly=True, secure=True, samesite="strict")
    response.delete_cookie("fastsign_admin_stepup", path="/", httponly=True, secure=True, samesite="strict")
    return {"message": "Logged out successfully"}


@router.get("/me")
def get_current_user_info(current_user: models.User = Depends(get_current_user)):
    cancel_at = None
    if current_user.subscription_plan == "pro" and current_user.stripe_customer_id:
        try:
            subscriptions = stripe.Subscription.list(customer=current_user.stripe_customer_id, status="all")
            for sub in subscriptions.data:
                if sub.status in ["active", "trialing"]:
                    if sub.cancel_at_period_end or sub.cancel_at:
                        cancel_at = sub.cancel_at or sub.current_period_end
                    print(f"DEBUG STRIPE: Sub Status = {sub.status}, Canceled = {bool(cancel_at)}")
                    break
        except Exception as e:
            print(f"Stripe Fetch Error: {e}")

    return {
        "id": current_user.id,
        "full_name": current_user.full_name,
        "email": current_user.email,
        "is_verified": current_user.is_verified,
        "is_admin": is_admin_user(current_user),
        "subscription_plan": current_user.subscription_plan,
        "billing_cycle": current_user.billing_cycle,
        "cancel_at": cancel_at,
        "documents_count": current_user.total_uploads or 0,
        "email_notifications": current_user.email_notifications,
        "agreement_signed_notifications": getattr(current_user, "agreement_signed_notifications", True),
        "agreement_declined_notifications": getattr(current_user, "agreement_declined_notifications", True),
        "agreement_opened_notifications": getattr(current_user, "agreement_opened_notifications", False),
        "payment_received_notifications": current_user.payment_received_notifications,
        "automated_reminders": getattr(current_user, "automated_reminders", True),
        "allow_recipient_decline": getattr(current_user,"allow_recipient_decline",True),
        "reminder_days": getattr(current_user, 'reminder_days', 3),
        "company_name": current_user.company_name,
        "company_logo_url": current_user.company_logo_url
    }

@router.post("/privacy/export")
@limiter.limit("3/hour")
def export_account_data(
    request: Request,
    body: PrivacyExportRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect current password")

    def selected(record, names):
        return {name: getattr(record, name) for name in names.split()}

    user_id = current_user.id
    documents = db.query(models.Document).filter(models.Document.owner_id == user_id).all()
    templates = db.query(models.Template).filter(models.Template.owner_id == user_id).all()
    payments = db.query(models.DocumentPayment).join(models.Document).filter(
        models.Document.owner_id == user_id
    ).all()
    activity = db.query(models.ActivityLog).filter(models.ActivityLog.user_id == user_id).all()
    security = db.query(models.AccountSecurityEvent).filter(
        models.AccountSecurityEvent.user_id == user_id
    ).all()
    devices = db.query(models.KnownLoginDevice).filter(
        models.KnownLoginDevice.user_id == user_id
    ).all()

    data = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Account information and owned-document metadata only; not a complete Article 15 disclosure.",
        "account": selected(current_user,
            "id full_name email is_verified created_at last_login company_name "
            "subscription_plan subscription_end_date billing_cycle email_notifications "
            "agreement_signed_notifications agreement_declined_notifications "
            "agreement_opened_notifications payment_received_notifications "
            "automated_reminders allow_recipient_decline reminder_days"),
        "documents": [
            selected(d, "id title status created_at signed_at is_deleted deleted_at expires_on")
            for d in documents
        ],
        "templates": [
            selected(t, "id title created_at") for t in templates
        ],
        "document_payments": [
            selected(p, "document_id amount_cents currency description status paid_at created_at")
            for p in payments
        ],
        "account_activity": [
            selected(a, "action details ip_address created_at") for a in activity
        ],
        "security_activity": [
            selected(e, "event_type details ip_address device_label created_at")
            for e in security
        ],
        "known_login_devices": [
            selected(d, "device_label last_seen_at") for d in devices
        ],
        "omitted": (
            "PDF files, signer and recipient details, security credentials, "
            "and third-party Stripe records. Request a reviewed copy via Privacy Request."
        )
    }

    return Response(
        content=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="fastsign-account-data.json"',
            "Cache-Control": "no-store"
        }
    )

@router.put("/name")
def update_profile(data: schemas.ProfileUpdateRequest, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    current_user.full_name = data.full_name
    db.commit()
    return {"message": "Profile updated successfully", "full_name": current_user.full_name}


@router.get("/verify")
def verify_email(token: str, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        token_type: str = payload.get("type")
        if token_type != "verify_email":
            return RedirectResponse(url=f"{settings.FRONTEND_URL}/email_error.html")
    except Exception:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/email_error.html")

    if email is None:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/email_error.html")

    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/email_error.html")

    if user.is_verified:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/login.html?already_verified=true")

    user.is_verified = True
    db.commit()
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/email_success.html")

@router.post("/forgot-password")
@limiter.limit("3/15minutes")
def forgot_password(request: Request, body: schemas.ForgotPasswordRequest, db: Session = Depends(get_db)):
    email = normalize_email(body.email)

    _reserve_auth_or_429(
        db,
        email,
        "password_reset_request"
    )

    user = (db.query(models.User).filter(func.lower(models.User.email) == email).first())
    if not user:
        return {"message": "If an account exists, a reset link has been sent."}

    reset_token = create_access_token(
        data={
            "sub": user.email,
            "version":
                user.reset_token_version or 0,
            "type": "password_reset"
        },
        expires_delta=timedelta(
            minutes=15
        )
    )
    _reserve_auth_email_or_429(
        db,
        user,
        "password_reset"
    )
    reset_url = f"{settings.BACKEND_URL}/api/auth/reset-password/verify?token={reset_token}"

    print(f"\n--- MOCK EMAIL ---", flush=True)
    print(f"To: {user.email}", flush=True)
    print(f"Subject: Reset your FastSign password", flush=True)
    print(f"Link: {reset_url}", flush=True)
    print(f"------------------\n", flush=True)

    return {"message": "If an account exists, a reset link has been sent."}


@router.put("/password")
def update_password(request: Request, data: schemas.PasswordUpdateRequest, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not verify_password(data.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=400,
            detail="Incorrect current password"
        )

    if verify_password(
        data.new_password,
        current_user.hashed_password
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "New password cannot be the "
                "same as the current password"
            )
        )

    current_user.hashed_password = (
        hash_password(
            data.new_password
        )
    )

    current_user.session_version = (current_user.session_version or 0) + 1

    db.commit()
    record_event(db, current_user, request, "password_changed",
                 "Your account password was changed. Existing sessions were revoked.", alert=True)

    return {
        "message":
            "Password updated successfully"
    }

@router.post("/reset-password")
@limiter.limit("10/15minutes")
def reset_password(request: Request, data: schemas.ResetPasswordRequest, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(data.token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        token_version: int = payload.get("version")
        token_type: str = payload.get("type")
        if email is None or token_type != "password_reset":
            raise HTTPException(status_code=400, detail="Invalid token.")
    except (JWTError, Exception):
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")

    user = (db.query(models.User).filter(func.lower(models.User.email) == normalize_email(email)).first())
    if not user or token_version != user.reset_token_version:
        raise HTTPException(status_code=400, detail="The reset link has expired or is invalid.")
    if verify_password(data.new_password, user.hashed_password):
        raise HTTPException(
            status_code=400,
            detail=("New password cannot be the same as the current password")
        )
    user.hashed_password = hash_password(data.new_password)
    user.reset_token_version = (user.reset_token_version or 0) + 1
    user.session_version = (user.session_version or 0) + 1

    db.commit()
    record_event(db, user, request, "password_reset",
                 "Your account password was reset. Existing sessions were revoked.", alert=True)
    return {"message": "Password has been reset successfully."}

@router.get("/reset-password/verify")
def verify_reset_link(token: str, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        token_version: int = payload.get("version")
        token_type: str = payload.get("type")
        if email is None or token_type != "password_reset":
            return RedirectResponse(url=f"{settings.FRONTEND_URL}/forgot_password.html?expired=true")

        user = db.query(models.User).filter(models.User.email == email).first()
        if not user or token_version != user.reset_token_version:
            return RedirectResponse(url=f"{settings.FRONTEND_URL}/forgot_password.html?expired=true")
    except ExpiredSignatureError:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/forgot_password.html?expired=true")
    except (JWTError, Exception):
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/forgot_password.html?expired=true")

    return RedirectResponse(url=f"{settings.FRONTEND_URL}/reset_password.html?token={token}")


@router.post("/resend-verification")
@limiter.limit("3/15minutes")
def resend_verification(request: Request, body: schemas.ResendVerificationRequest, db: Session = Depends(get_db)):
    email = normalize_email(body.email)

    _reserve_auth_or_429(
        db,
        email,
        "verification_resend"
    )

    user = (db.query(models.User).filter(func.lower(models.User.email) == email).first())
    if user and not user.is_verified:
        _reserve_auth_email_or_429(
            db,
            user,
            "verification"
        )
        verification_token = create_access_token(data={"sub": user.email, "type": "verify_email"}, expires_delta=timedelta(minutes=30))
        verify_url = f"{settings.BACKEND_URL}/api/auth/verify?token={verification_token}"

        print(f"\n--- MOCK EMAIL (RESEND VERIFICATION) ---", flush=True)
        print(f"To: {user.email}", flush=True)
        print(f"Subject: Verify your FastSign account", flush=True)
        print(f"Link: {verify_url}", flush=True)
        print(f"----------------------------------------\n", flush=True)

    return {"message": "If an unverified account exists, a new verification link has been sent."}



@router.get("/security/activity")
def security_activity(db: Session = Depends(get_db),
                      current_user: models.User = Depends(get_current_user)):
    events = db.query(models.AccountSecurityEvent).filter(
        models.AccountSecurityEvent.user_id == current_user.id
    ).order_by(models.AccountSecurityEvent.created_at.desc(),
               models.AccountSecurityEvent.id.desc()).limit(10).all()
    return {"events": [
        {"id": e.id, "type": e.event_type, "details": e.details,
         "device": e.device_label, "ip": e.ip_address,
         "created_at": e.created_at.isoformat() if e.created_at else None}
        for e in events
    ]}


@router.post("/security/logout-all")
@limiter.limit("3/hour")
def logout_all_devices(request: Request, response: Response,
                       body: LogoutAllRequest, db: Session = Depends(get_db),
                       current_user: models.User = Depends(get_current_user)):
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect current password")

    # Lock the user row and atomically invalidate every existing session JWT.
    user = db.query(models.User).filter(models.User.id == current_user.id).with_for_update().one()
    user.session_version = (user.session_version or 0) + 1
    db.query(models.KnownLoginDevice).filter(
        models.KnownLoginDevice.user_id == user.id
    ).delete(synchronize_session=False)
    db.commit()

    record_event(db, user, request, "sessions_revoked",
                 "All active sessions were revoked by the account owner.", alert=True)
    response.delete_cookie("fastsign_token", path="/", httponly=True, secure=True, samesite="strict")
    response.delete_cookie(DEVICE_COOKIE, path="/", httponly=True, secure=True, samesite="strict")
    return {"message": "All devices logged out. Please sign in again."}


@router.delete("/account")
@limiter.limit("3/hour")
def delete_user_account(
    request: Request,
    response: Response,
    body: DeleteAccountRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    # A visible confirmation modal is not authorization. Reauthenticate on the server.
    user = db.query(models.User).filter(
        models.User.id == current_user.id
    ).with_for_update().one()
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect current password")

    if user.stripe_connect_account_id:
        raise HTTPException(
            status_code=409,
            detail="Disconnect your Stripe Connect account through support before deleting your account."
        )

    if user.stripe_customer_id:
        try:
            subscriptions = stripe.Subscription.list(
                customer=user.stripe_customer_id, status="all", limit=100
            )
        except stripe.error.InvalidRequestError as exc:
            # Do not delete an account when billing status cannot be established.
            raise HTTPException(status_code=502, detail="Could not verify the Stripe billing profile.") from exc
        except stripe.error.StripeError as exc:
            raise HTTPException(status_code=502, detail="Could not verify the Stripe subscriptions.") from exc

        if any(subscription.status not in {"canceled", "incomplete_expired"}
               for subscription in subscriptions.auto_paging_iter()):
            raise HTTPException(
                status_code=409,
                detail="Resolve or cancel your Stripe subscription before deleting your account."
            )

    # A payment that is being processed must be reconciled before erasing its document.
    outstanding_payment = (
        db.query(models.DocumentPayment.id)
        .join(models.Document, models.DocumentPayment.document_id == models.Document.id)
        .filter(
            models.Document.owner_id == user.id,
            or_(
                models.DocumentPayment.status == "processing",
                and_(
                    models.DocumentPayment.stripe_checkout_session_id.isnot(None),
                    models.DocumentPayment.status != "paid"
                )
            )
        )
        .first()
    )
    if outstanding_payment:
        raise HTTPException(status_code=409, detail="An agreement payment has a pending checkout or is still processing.")

    db.query(models.ActivityLog).filter(
        models.ActivityLog.user_id == user.id
    ).delete(synchronize_session=False)

    stripe_customer_to_delete = user.stripe_customer_id
    user_docs = db.query(models.Document).filter(models.Document.owner_id == current_user.id).all()
    user_templates = db.query(models.Template).filter(models.Template.owner_id == current_user.id).all()

    file_paths = [p for doc in user_docs for p in (doc.file_url, doc.signed_file_url) if p]
    file_paths += [tpl.file_path for tpl in user_templates if tpl.file_path]
    logo_path = _stored_user_logo_path_for_previous(user.company_logo_url, user.id)
    if logo_path:
        file_paths.append(str(logo_path))

    try:
        if stripe_customer_to_delete:
            db.add(models.PendingStripeCustomerDeletion(
                stripe_customer_id=stripe_customer_to_delete
            ))
        enqueue_file_deletions(db, file_paths)
        for doc in user_docs: db.delete(doc)
        for tpl in user_templates: db.delete(tpl)
        db.delete(user)
        db.commit()
    except Exception:
        db.rollback()
        raise

    for path in file_paths:
        try:
            if os.path.isfile(path): os.remove(path)
        except OSError as exc:
            print(f"Account file cleanup failed: {exc}", flush=True)
    # Only delete the Stripe customer after the local transaction succeeded.
    # Failure is surfaced, not silently claimed as successful Stripe cleanup.

    response.delete_cookie("fastsign_token", path="/", httponly=True, secure=True, samesite="strict")
    response.delete_cookie(DEVICE_COOKIE, path="/", httponly=True, secure=True, samesite="strict")
    return {
        "message": "FastSign account deleted.",
        "stripe_customer_cleanup_queued": bool(stripe_customer_to_delete)
    }


@router.put("/settings")
async def update_settings(settings_data: schemas.SettingsUpdate, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if settings_data.email_notifications is not None:
        current_user.email_notifications = settings_data.email_notifications
    if settings_data.agreement_signed_notifications is not None:
        current_user.agreement_signed_notifications = (settings_data.agreement_signed_notifications)
    if settings_data.agreement_declined_notifications is not None:
        current_user.agreement_declined_notifications = (settings_data.agreement_declined_notifications)
    if settings_data.agreement_opened_notifications is not None:
        current_user.agreement_opened_notifications = (settings_data.agreement_opened_notifications)
    if settings_data.payment_received_notifications is not None:
        current_user.payment_received_notifications = (settings_data.payment_received_notifications)
    if settings_data.allow_recipient_decline is not None:
        current_user.allow_recipient_decline = (settings_data.allow_recipient_decline)
    if settings_data.automated_reminders is not None:
        current_user.automated_reminders = settings_data.automated_reminders
    if settings_data.reminder_days is not None:
        current_user.reminder_days = settings_data.reminder_days
    if 'company_name' in settings_data.model_fields_set:
        current_user.company_name = settings_data.company_name if settings_data.company_name else None
    if "company_logo_url" in settings_data.model_fields_set:
        raise HTTPException(status_code=400, detail="Use the logo upload/remove endpoints to change the logo.")
    db.commit()
    return {"message": "Settings updated"}

def _stored_user_logo_path_for_previous(url: str | None, user_id: str) -> Path | None:
    """Never use a client-controlled branding URL directly as a filesystem path."""
    url = url or ""
    filename = Path(url).name
    # Legacy SVG images can still be removed, but new active SVG uploads are disabled.
    valid_name = re.fullmatch(
        rf"{re.escape(user_id)}_[0-9a-f]{{8}}\.(?:png|jpg|jpeg|webp|svg)",
        filename,
        flags=re.IGNORECASE,
    )
    if not valid_name or url != f"/logos/{filename}":
        return None

    logos_root = Path("logos").resolve()
    path = (logos_root / filename).resolve()
    return path if path.parent == logos_root else None


@router.post("/logo")
async def upload_company_logo(
    file: UploadFile = File(...),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    MAX_SIZE = 1 * 1024 * 1024
    allowed = {"PNG": ("image/png", "png"), "JPEG": ("image/jpeg", "jpg"), "WEBP": ("image/webp", "webp")}
    contents = await file.read(MAX_SIZE + 1)
    if len(contents) > MAX_SIZE:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 1MB.")

    try:
        with Image.open(BytesIO(contents)) as image:
            image_format = image.format
            if image_format not in allowed or file.content_type != allowed[image_format][0]:
                raise ValueError("Image type mismatch")
            if image.width > 4096 or image.height > 4096:
                raise ValueError("Image dimensions exceed 4096 pixels")
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(status_code=400, detail="Invalid logo image. Use PNG, JPG or WebP (up to 4096 pixels per side).")

    logos_dir = "logos"
    os.makedirs(logos_dir, exist_ok=True)
    previous_logo_url = current_user.company_logo_url
    ext = allowed[image_format][1]
    filename = f"{current_user.id}_{uuid.uuid4().hex[:8]}.{ext}"
    file_path = os.path.join(logos_dir, filename)

    with open(file_path, "wb") as f:
        f.write(contents)

    current_user.company_logo_url = f"/{file_path}"
    db.commit()

    old_path = _stored_user_logo_path_for_previous(previous_logo_url, current_user.id)
    if old_path and old_path.is_file():
        try:
            old_path.unlink()
        except OSError:
            pass

    return {"logo_url": f"/{file_path}"}


@router.delete("/logo")
async def remove_company_logo(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.company_logo_url:
        old_path = _stored_user_logo_path_for_previous(current_user.company_logo_url, current_user.id)
        current_user.company_logo_url = None
        db.commit()
        if old_path and old_path.is_file():
            try:
                old_path.unlink()
            except OSError:
                pass

    return {"message": "Logo removed"}