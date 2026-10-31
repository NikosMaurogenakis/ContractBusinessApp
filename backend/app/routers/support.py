from fastapi import APIRouter, HTTPException, Request, Depends
import httpx, re
from app.schemas import support as schemas
from app.core.config import settings
from app.core.security import limiter
from calendar import monthrange
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.db import models
from app.services.support_email import print_support_email_preview

router = APIRouter(prefix="/api", tags=["Support"])

def _next_calendar_month(value: datetime) -> datetime:
    year = value.year + (value.month == 12)
    month = (value.month % 12) + 1
    return value.replace(
        year=year, month=month,
        day=min(value.day, monthrange(year, month)[1])
    )

def _redact_support_message(message: str) -> str:
    message = re.sub(r"(?i)\b(?:https?://|localhost:)\S+", "[link removed]", message)
    return re.sub(
        r"(?i)\b(?:token|magic|password|secret|api_key)\s*[:=]\s*\S+",
        "[credential removed]", message
    )

@router.post("/support")
@limiter.limit("3/hour")
async def receive_support_ticket(request: Request, ticket: schemas.SupportTicket, db: Session = Depends(get_db)):
    if not ticket.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be blank")
    
    if ticket.privacy_request_type:
        now = datetime.now(timezone.utc)
        case = models.PrivacyRequest(
            email=str(ticket.email).strip().lower(),
            request_type=ticket.privacy_request_type,
            details=ticket.message.strip(),
            due_at=_next_calendar_month(now),
        )
        db.add(case)
        db.commit()
        db.refresh(case)

        print(f"Privacy request received: {case.id} ({case.request_type})", flush=True)

        if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID:
            try:
                async with httpx.AsyncClient(timeout=8) as client:
                    await client.post(
                        f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                        data={
                            "chat_id": settings.TELEGRAM_CHAT_ID,
                            "text": f"FastSign privacy request: {case.id}"
                        }
                    )
            except httpx.HTTPError:
                print(f"Privacy notification failed for {case.id}", flush=True)

        return {
            "message": "Privacy request recorded. Identity verification may be required.",
            "reference": case.id
        }
    
    # Telegram parses HTML when parse_mode=HTML: escape all user-controlled fields.
    case = models.SupportCase(
    email=str(ticket.email).strip().lower(),
    message=_redact_support_message(ticket.message.strip())
    )
    
    db.add(case)
    db.commit()
    db.refresh(case)

    try:
        print_support_email_preview(
            to=settings.SUPER_ADMIN_EMAIL,
            reply_to=case.email,
            ticket_id=case.id,
            message=case.message,
        )
    except Exception:
        print(f"Support email preview failed for case {case.id}", flush=True)

    if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                response = await client.post(
                    f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                    data={
                        "chat_id": settings.TELEGRAM_CHAT_ID,
                        "text": f"New FastSign support ticket: {case.id}"
                    }
                )
                response.raise_for_status()
        except httpx.HTTPError:
            print(f"Support notification failed for case {case.id}", flush=True)

    return {
        "message": "Support ticket recorded.",
        "reference": case.id
    }