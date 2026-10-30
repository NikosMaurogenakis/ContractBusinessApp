from fastapi import FastAPI, Request
import asyncio
import os
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from slowapi.errors import RateLimitExceeded
import stripe
from urllib.parse import urlsplit
from app.db import models
from app.db.database import engine
from app.core.config import settings
from app.core.security import limiter
from app.services.realtime import shutdown_realtime, ping_realtime_redis
from app.routers import auth, documents, templates, billing, admin, support, payments

@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("FASTSIGN_ENV", "development").lower() == "production":
        if not settings.RECAPTCHA_SECRET_KEY:
            raise RuntimeError("RECAPTCHA_SECRET_KEY is required in production")
        if urlsplit(settings.FRONTEND_URL).scheme != "https":
            raise RuntimeError("HTTPS FRONTEND_URL is required in production")
    models.Base.metadata.create_all(
        bind=engine
    )

    # Periodic reminders and cleanup run in the dedicated worker service,
    # never in each API process (including uvicorn --reload / multiple replicas).
    try:
        yield

    finally:
        print(
            "Shutting down FastSign..."
        )

        await shutdown_realtime()

        print(
            "FastSign shutdown complete."
        )

app = FastAPI(title="FastSign API", lifespan=lifespan)


@app.get("/health/live", include_in_schema=False)
async def health_live():
    # Liveness says only that the ASGI server can answer requests.
    return {"status": "ok"}


def _database_is_ready():
    # Keep synchronous SQLAlchemy I/O off the async request event loop.
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


@app.get("/health/ready", include_in_schema=False)
async def health_ready():
    # A failed dependency makes this replica ineligible for traffic.
    # Do not expose database/Redis/filesystem internals to callers.
    try:
        await asyncio.wait_for(
            asyncio.to_thread(_database_is_ready), timeout=4.0
        )
        redis_ok = await asyncio.wait_for(
            ping_realtime_redis(), timeout=3.0
        )
        if not redis_ok:
            raise RuntimeError("Redis unavailable")
        storage_paths = (
            "uploads", "signed_documents", "templates_storage", "logos"
        )
        if not all(
            os.path.isdir(path) and os.access(path, os.R_OK | os.W_OK)
            for path in storage_paths
        ):
            raise RuntimeError("Document storage unavailable")
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable"},
            headers={"Cache-Control": "no-store"},
        )
    return {"status": "ok"}

stripe.api_key = settings.STRIPE_SECRET_KEY

def _configured_origin(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("FRONTEND_URL and BACKEND_URL must be absolute HTTP(S) URLs")
    return f"{parsed.scheme}://{parsed.netloc}"


FRONTEND_ORIGIN = _configured_origin(settings.FRONTEND_URL)
BACKEND_ORIGIN = _configured_origin(settings.BACKEND_URL)
TRUSTED_BROWSER_ORIGINS = {FRONTEND_ORIGIN, BACKEND_ORIGIN}

# Retain the existing second local frontend address only for development.
if urlsplit(FRONTEND_ORIGIN).hostname in {"localhost", "127.0.0.1"}:
    TRUSTED_BROWSER_ORIGINS.add("http://172.21.0.1:8080")

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(TRUSTED_BROWSER_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def protect_cookie_authenticated_mutations(request: Request, call_next):
    # SameSite cookies do not replace CSRF validation. Require a trusted
    # browser origin on every state-changing request using an auth cookie.
    has_auth_cookie = (
        "fastsign_token" in request.cookies
        or any(name.startswith("fastsign_signing_") for name in request.cookies)
    )
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and has_auth_cookie:
        origin = request.headers.get("origin")
        if origin not in TRUSTED_BROWSER_ORIGINS:
            return JSONResponse(
                status_code=403,
                content={"detail": "Untrusted request origin"},
            )
    return await call_next(request)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = f"frame-ancestors 'self' {settings.FRONTEND_URL}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers.setdefault("Cache-Control", "private, no-store")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": ("Too many requests. Please wait and try again.")})

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)

app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(templates.router)
app.include_router(billing.router)
app.include_router(payments.router)
app.include_router(admin.router)
app.include_router(support.router)