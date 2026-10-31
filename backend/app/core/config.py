from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB_NAME: str
    POSTGRES_DB_HOST: str

    # Auth / JWT
    SECRET_KEY: str
    ALGORITHM: str

    # URLs
    FRONTEND_URL: str
    BACKEND_URL: str = "http://localhost:8000"

    # Telegram (support tickets)
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    TELEGRAM_CHAT_ID: Optional[str] = None

    # Admin / Email
    SUPER_ADMIN_EMAIL: Optional[str] = None
    SUPER_ADMIN_USER_ID: Optional[str] = None
    SUPER_ADMIN_TOTP_SECRET: Optional[str] = None
    SUPER_SENDER_PASSWORD: Optional[str] = None

    # Stripe
    STRIPE_SECRET_KEY: Optional[str] = None
    STRIPE_PRICE_MONTHLY: Optional[str] = None
    STRIPE_PRICE_ANNUAL: Optional[str] = None
    STRIPE_WEBHOOK_SECRET: Optional[str] = None
    STRIPE_CONNECT_WEBHOOK_SECRET: Optional[str] = None

    # reCAPTCHA
    RECAPTCHA_SECRET_KEY: Optional[str] = None

    # PDF cryptographic seal
    PDF_SEAL_CERT_PATH: Optional[str] = None
    PDF_SEAL_PASSPHRASE: Optional[str] = None


settings = Settings()