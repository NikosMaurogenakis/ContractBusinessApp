from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db import models
from app.db.database import get_db
from app.core.config import settings
from app.core.security import get_current_user
from pydantic import BaseModel
from typing import Literal

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/data")
async def get_admin_data(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if current_user.email != settings.SUPER_ADMIN_EMAIL:
        raise HTTPException(status_code=403, detail="Access Forbidden. Admins only.")

    users = db.query(models.User).order_by(models.User.id.desc()).all()
    total_users = len(users)
    verified_users = sum(1 for user in users if user.is_verified)
    total_documents = db.query(models.Document).count()

    active_limit = datetime.now(timezone.utc) - timedelta(days=7)
    active_users = sum(1 for user in users if user.last_login and user.last_login >= active_limit)

    users_data = []
    for user in users:
        user_docs = db.query(models.Document).filter(models.Document.owner_id == user.id).order_by(models.Document.id.desc()).all()
        docs_list = [{
            "title": doc.title, "status": doc.status, "signer_email": doc.signer_email,
            "created_at": doc.created_at.isoformat() if doc.created_at else None
        } for doc in user_docs]

        user_templates = db.query(models.Template).filter(models.Template.owner_id == user.id).order_by(models.Template.id.desc()).all()
        templates_list = [{
            "id": tpl.id, "title": tpl.title,
            "created_at": tpl.created_at.isoformat() if hasattr(tpl.created_at, 'isoformat') else str(tpl.created_at)
        } for tpl in user_templates]

        users_data.append({
            "id": user.id, "email": user.email, "full_name": user.full_name,
            "is_verified": user.is_verified, "documents": docs_list, "templates": templates_list
        })

    return {
        "stats": {"total_users": total_users, "verified_users": verified_users, "total_documents": total_documents, "active_users": active_users},
        "users": users_data
    }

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
    db.commit()
    return {"id": case.id, "status": case.status}