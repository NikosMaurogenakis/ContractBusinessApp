import smtplib, os
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from jose import jwt
from app.core.config import settings

sender_email = settings.SUPER_ADMIN_EMAIL
sender_password = settings.SUPER_SENDER_PASSWORD

def log_dev_link(url: str, label: str = "Link") -> None:
    if os.getenv("FASTSIGN_ENV", "").strip().lower() == "development":
        print(f"{label}: {url}", flush=True)

def send_payment_received_email_mock(
    receiver_email: str,
    payer_email: str | None,
    doc_title: str,
    amount: str,
    currency: str,
    payment_id: str
) -> None:

    title = " ".join((doc_title or "").split())
    payer = " ".join((payer_email or "Not available").split())

    print(
        "\n--- MOCK EMAIL (PAYMENT RECEIVED) ---\n"
        f"To: {receiver_email}\n"
        f"Subject: Payment received for {title}\n"
        f"Agreement: {title}\n"
        f"Customer: {payer}\n"
        f"Amount: {amount} {currency}\n"
        f"Payment reference: {payment_id}\n"
        "-------------------------------------\n",
        flush=True
    )

SIGNING_MAGIC_TOKEN_LIFETIME = timedelta(
    days=7
)

def create_signing_magic_token(
    receiver_email: str,
    secure_token: str,
    signer_id: str | None = None
):
    now = datetime.now(
        timezone.utc
    )

    payload = {
        "type": "signing_magic",
        "sub": (
            receiver_email
            .lower()
            .strip()
        ),
        "doc": secure_token,
        "iat": now,
        "exp": (
            now
            + SIGNING_MAGIC_TOKEN_LIFETIME
        )
    }

    if signer_id:
        payload["signer"] = signer_id

    return jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM
    )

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

def send_multi_signer_reminder_email(
    receiver_email: str,
    doc_title: str,
    secure_token: str,
    signer_id: str
):
    magic_token = create_signing_magic_token(
        receiver_email,
        secure_token,
        signer_id
    )

    sign_url = (
        f"{settings.FRONTEND_URL}/sign.html"
        f"?token={secure_token}"
        f"&signer={signer_id}"
        f"#magic={magic_token}"
    )

    print(f"\n--- MOCK EMAIL (MULTI-SIGNER REMINDER) ---", flush=True)
    print(f"To: {receiver_email}", flush=True)
    print(f"Subject: Action Required: Please sign {doc_title}", flush=True)
    log_dev_link(sign_url)
    print(f"-------------------------------------------\n", flush=True)

def send_reminder_email(
    receiver_email: str,
    doc_title: str,
    secure_token: str
):
    magic_token = create_signing_magic_token(
        receiver_email,
        secure_token
    )

    sign_url = (
        f"{settings.FRONTEND_URL}/sign.html"
        f"?token={secure_token}"
        f"#magic={magic_token}"
    )

    print(f"\n--- MOCK EMAIL (REMINDER) ---", flush=True)
    print(f"To: {receiver_email}", flush=True)
    print(f"Subject: Action Required: Please sign {doc_title}", flush=True)
    log_dev_link(sign_url)
    print(f"-----------------------------\n", flush=True)

def send_reminder_email_real(receiver_email: str, doc_title: str, secure_token: str):

    magic_token = create_signing_magic_token(
        receiver_email,
        secure_token
    )

    sign_url = (
        f"{settings.FRONTEND_URL}/sign.html"
        f"?token={secure_token}"
        f"#magic={magic_token}"
    )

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