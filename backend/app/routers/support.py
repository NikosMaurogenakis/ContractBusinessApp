from fastapi import APIRouter, HTTPException, Request
import httpx
from app.schemas import support as schemas
from app.core.config import settings
from app.core.security import limiter

router = APIRouter(prefix="/api", tags=["Support"])

@router.post("/support")
@limiter.limit("3/hour")
async def receive_support_ticket(request: Request, ticket: schemas.SupportTicket):
    telegram_msg = (
        f"🚨 <b>Νέο Support Ticket | FastSign</b>\n\n"
        f"👤 <b>Από:</b> {ticket.email}\n"
        f"🔗 <b>Link:</b> {ticket.doc_link if ticket.doc_link else 'Δεν δόθηκε'}\n\n"
        f"💬 <b>Μήνυμα:</b>\n{ticket.message}"
    )
    telegram_url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"

    async with httpx.AsyncClient() as client:
        response = await client.post(telegram_url, data={
            "chat_id": settings.TELEGRAM_CHAT_ID, "text": telegram_msg, "parse_mode": "HTML"
        })

    if response.status_code != 200:
        raise HTTPException(status_code=500, detail="Failed to send message.")

    return {"message": "Support ticket sent successfully!"}