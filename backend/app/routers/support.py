from fastapi import APIRouter, HTTPException, Request
from html import escape
import httpx
from app.schemas import support as schemas
from app.core.config import settings
from app.core.security import limiter

router = APIRouter(prefix="/api", tags=["Support"])

@router.post("/support")
@limiter.limit("3/hour")
async def receive_support_ticket(request: Request, ticket: schemas.SupportTicket):
    if not ticket.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be blank")

    # Telegram parses HTML when parse_mode=HTML: escape all user-controlled fields.
    safe_email = escape(str(ticket.email))
    safe_link = escape(ticket.doc_link or "Δεν δόθηκε")
    safe_message = escape(ticket.message)
    telegram_msg = (
        f"🚨 <b>Νέο Support Ticket | FastSign</b>\n\n"
        f"👤 <b>Από:</b> {safe_email}\n"
        f"🔗 <b>Link:</b> {safe_link}\n\n"
        f"💬 <b>Μήνυμα:</b>\n{safe_message}"
    )
    telegram_url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"

    async with httpx.AsyncClient() as client:
        response = await client.post(telegram_url, data={
            "chat_id": settings.TELEGRAM_CHAT_ID, "text": telegram_msg, "parse_mode": "HTML"
        })

    if response.status_code != 200:
        raise HTTPException(status_code=500, detail="Failed to send message.")

    return {"message": "Support ticket sent successfully!"}