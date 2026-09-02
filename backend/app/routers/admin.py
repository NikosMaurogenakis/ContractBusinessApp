from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db import models
from app.db.database import get_db
from app.core.config import settings
from app.core.security import get_current_user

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