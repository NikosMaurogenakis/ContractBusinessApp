from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, text
from app.db import models
from app.db.database import get_db
from app.core.config import settings
from app.core.security import get_current_user, limiter
from app.core.admin_security import is_admin_user, assert_admin_session
from pydantic import BaseModel
from typing import Literal
from datetime import datetime, timedelta, timezone

def require_admin(request: Request, current_user: models.User = Depends(get_current_user)):
    if not is_admin_user(current_user):
        raise HTTPException(status_code=403, detail="Admins only")
    assert_admin_session(request, current_user)
    return current_user

router = APIRouter(
    prefix="/api/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)]
)

@router.get("/access", status_code=204, include_in_schema=False)
def admin_access():
    return Response(status_code=204)

@router.get("/stats")
@limiter.limit("10/minute")
def get_admin_stats(request: Request, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not settings.SUPER_ADMIN_EMAIL or current_user.email.casefold() != settings.SUPER_ADMIN_EMAIL.strip().casefold():
        raise HTTPException(status_code=403, detail="Admins only")

    db.execute(text("SET LOCAL statement_timeout = '2500ms'"))
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    total, verified, active = db.query(
        func.count(models.User.id),
        func.count(models.User.id).filter(models.User.is_verified.is_(True)),
        func.count(models.User.id).filter(models.User.last_login >= cutoff)
    ).one()
    documents = db.query(func.count(models.Document.id)).filter(models.Document.is_deleted.is_(False)).scalar()
    return {"total_users": total, "verified_users": verified, "active_users": active, "total_documents": documents}


@router.get("/data")
@limiter.limit("30/minute")
def get_admin_data(request: Request, q: str = Query("", max_length=100), offset: int = Query(0, ge=0, le=50000),
                   limit: int = Query(25, ge=1, le=50), db: Session = Depends(get_db),
                   current_user: models.User = Depends(get_current_user)):
    if not settings.SUPER_ADMIN_EMAIL or current_user.email.casefold() != settings.SUPER_ADMIN_EMAIL.strip().casefold():
        raise HTTPException(status_code=403, detail="Admins only")

    db.execute(text("SET LOCAL statement_timeout = '2500ms'"))
    query = db.query(models.User.id, models.User.full_name, models.User.email, models.User.is_verified)
    search = q.strip().casefold()

    if search:
        if len(search) < 2:
            raise HTTPException(status_code=422, detail="Search requires at least two characters")
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.filter(or_(
            func.lower(models.User.email).like(escaped, escape="\\"),
            func.lower(models.User.full_name).like(escaped, escape="\\"),
            models.User.id.like(escaped, escape="\\")
        ))

    rows = query.order_by(models.User.created_at.desc(), models.User.id.desc()).offset(offset).limit(limit + 1).all()
    page = rows[:limit]
    ids = [u.id for u in page]

    docs = dict(db.query(models.Document.owner_id, func.count(models.Document.id)).filter(
        models.Document.owner_id.in_(ids), models.Document.is_deleted.is_(False)
    ).group_by(models.Document.owner_id).all()) if ids else {}

    templates = dict(db.query(models.Template.owner_id, func.count(models.Template.id)).filter(
        models.Template.owner_id.in_(ids)
    ).group_by(models.Template.owner_id).all()) if ids else {}

    return {
        "users": [{
            "id": u.id, "full_name": u.full_name, "email": u.email,
            "is_verified": u.is_verified, "documents_count": docs.get(u.id, 0),
            "templates_count": templates.get(u.id, 0)
        } for u in page],
        "has_more": len(rows) > limit
    }

@router.get("/users/{user_id}/details")
@limiter.limit("30/minute")
def get_admin_user_details(request: Request, user_id: str, offset: int = Query(0, ge=0, le=50000),
                           limit: int = Query(25, ge=1, le=50), db: Session = Depends(get_db),
                           current_user: models.User = Depends(get_current_user)):
    if not settings.SUPER_ADMIN_EMAIL or current_user.email.casefold() != settings.SUPER_ADMIN_EMAIL.strip().casefold():
        raise HTTPException(status_code=403, detail="Admins only")

    db.execute(text("SET LOCAL statement_timeout = '2500ms'"))

    if not db.query(models.User.id).filter(models.User.id == user_id).first():
        raise HTTPException(status_code=404, detail="User not found")

    docs = db.query(
        models.Document.title, models.Document.status,
        models.Document.signer_email, models.Document.created_at
    ).filter(
        models.Document.owner_id == user_id,
        models.Document.is_deleted.is_(False)
    ).order_by(
        models.Document.created_at.desc(), models.Document.id.desc()
    ).offset(offset).limit(limit + 1).all()

    tpls = db.query(models.Template.title, models.Template.created_at).filter(
        models.Template.owner_id == user_id
    ).order_by(
        models.Template.created_at.desc(), models.Template.id.desc()
    ).offset(offset).limit(limit + 1).all()

    return {
        "documents": [{
            "title": d.title, "status": d.status, "signer_email": d.signer_email,
            "created_at": d.created_at.isoformat() if d.created_at else None
        } for d in docs[:limit]],
        "templates": [{
            "title": t.title,
            "created_at": t.created_at.isoformat() if t.created_at else None
        } for t in tpls[:limit]],
        "has_more": len(docs) > limit or len(tpls) > limit
    }

def audit_admin_change(db: Session, request: Request, user: models.User, event: str, details: str):
    db.add(models.AdminAuditEvent(
        admin_user_id=user.id, event_type=event,
        details=details[:255],
        ip_address=request.client.host if request.client else None
    ))

class PrivacyStatusUpdate(BaseModel):
    status: Literal["pending_verification", "in_review", "responded", "rejected", "closed"]
    identity_verified: bool = False

@router.get("/privacy-requests")
def list_privacy_requests(
    include_closed: bool = False,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if not settings.SUPER_ADMIN_EMAIL or current_user.email != settings.SUPER_ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Admins only")

    query = db.query(models.PrivacyRequest)
    if not include_closed:
        query = query.filter(models.PrivacyRequest.status != "closed")

    cases = query.order_by(
        models.PrivacyRequest.due_at.asc(),
        models.PrivacyRequest.created_at.asc()
    ).offset(max(offset, 0)).limit(100).all()

    return {"requests": [
        {
            "id": c.id, "email": c.email, "type": c.request_type,
            "details": c.details, "status": c.status,
            "created_at": c.created_at, "due_at": c.due_at,
            "verified_at": c.verified_at, "responded_at": c.responded_at
        }
        for c in cases
    ]}

@router.patch("/privacy-requests/{request_id}")
def update_privacy_request(
    request_id: str,
    request: Request,
    body: PrivacyStatusUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if not settings.SUPER_ADMIN_EMAIL or current_user.email != settings.SUPER_ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Admins only")

    case = db.query(models.PrivacyRequest).filter(
        models.PrivacyRequest.id == request_id
    ).with_for_update().first()

    if case is None:
        raise HTTPException(status_code=404, detail="Request not found")

    now = datetime.now(timezone.utc)

    if body.identity_verified and not case.verified_at:
        case.verified_at = now

    if body.status in {"in_review", "responded"} and not case.verified_at:
        raise HTTPException(status_code=409, detail="Verify identity before processing")

    if body.status == "closed" and case.status not in {"responded", "rejected"}:
        raise HTTPException(status_code=409, detail="Respond or reject before closing")

    if body.status in {"responded", "rejected"}:
        case.responded_at = now

    case.status = body.status
    audit_admin_change(db, request, current_user, "ADMIN_PRIVACY_STATUS", f"Request {case.id}: {body.status}")
    db.commit()
    return {"id": case.id, "status": case.status}

def _require_support_admin(
    current_user: models.User = Depends(get_current_user)
):
    admin_email = (settings.SUPER_ADMIN_EMAIL or "").strip().lower()
    if not admin_email or current_user.email.strip().lower() != admin_email:
        raise HTTPException(status_code=403, detail="Admins only")
    return current_user


class SupportCaseStatusUpdate(BaseModel):
    status: Literal["open", "closed"]


@router.get("/support-cases")
def list_support_cases(
    include_closed: bool = False,
    offset: int = 0,
    db: Session = Depends(get_db),
    admin: models.User = Depends(_require_support_admin)
):
    query = db.query(models.SupportCase)
    if not include_closed:
        query = query.filter(models.SupportCase.status == "open")

    cases = query.order_by(
        models.SupportCase.created_at.desc()
    ).offset(max(offset, 0)).limit(100).all()

    return {"tickets": [
        {
            "id": c.id, "email": c.email, "message": c.message,
            "status": c.status, "created_at": c.created_at,
            "closed_at": c.closed_at
        }
        for c in cases
    ]}

@router.patch("/support-cases/{case_id}")
def update_support_case(
    case_id: str,
    request: Request,
    body: SupportCaseStatusUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(_require_support_admin)
):
    case = db.query(models.SupportCase).filter(
        models.SupportCase.id == case_id
    ).with_for_update().first()

    if not case:
        raise HTTPException(status_code=404, detail="Ticket not found")

    case.status = body.status
    case.closed_at = datetime.now(timezone.utc) if body.status == "closed" else None
    audit_admin_change(db, request, admin, "ADMIN_SUPPORT_STATUS", f"Ticket {case.id}: {body.status}")
    db.commit()
    return {"id": case.id, "status": case.status}