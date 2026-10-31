
"""Simulated support email notifications (no real email sent)."""
import os

def _safe_header(value: str | None) -> str:
    return " ".join((value or "").split())

def print_support_email_preview(*, to: str | None, reply_to: str, ticket_id: str, message: str) -> None:
    if os.getenv("FASTSIGN_ENV", "development").strip().lower() == "production":
        return

    body = "\n".join(
        "  " + "".join(ch if ch.isprintable() else " " for ch in line)
        for line in message.splitlines()
    )
    print(
        "\n--- MOCK EMAIL (SUPPORT REQUEST - NOT SENT) ---\n"
        f"To: {_safe_header(to) or '[SUPER_ADMIN_EMAIL not configured]'}\n"
        "From: FastSign Support (simulated)\n"
        f"Reply-To: {_safe_header(reply_to)}\n"
        f"Subject: [FastSign Support #{_safe_header(ticket_id)}] New support request\n"
        f"Ticket ID: {_safe_header(ticket_id)}\n"
        f"Message:\n{body}\n"
        "--- END MOCK EMAIL ---\n",
        flush=True
    )
