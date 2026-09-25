from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from slowapi.errors import RateLimitExceeded
import asyncio, stripe
from app.db import models
from app.db.database import engine
from app.core.config import settings
from app.core.security import limiter
from app.services.background_jobs import check_for_reminders, check_for_reminders_multi_signer, cleanup_deleted_documents
from app.services.realtime import shutdown_realtime
from app.routers import auth, documents, templates, billing, admin, support

@asynccontextmanager
async def lifespan(app: FastAPI):
    models.Base.metadata.create_all(
        bind=engine
    )

    background_tasks = [
        asyncio.create_task(
            check_for_reminders(),
            name="check_for_reminders"
        ),
        asyncio.create_task(
            cleanup_deleted_documents(),
            name="cleanup_deleted_documents"
        ),
        asyncio.create_task(
            check_for_reminders_multi_signer(),
            name="check_for_reminders_multi_signer"
        )
    ]

    print(
        "FastSign background tasks started!"
    )

    try:
        yield

    finally:
        print(
            "Shutting down FastSign..."
        )

        for task in background_tasks:
            task.cancel()

        await asyncio.gather(
            *background_tasks,
            return_exceptions=True
        )

        await shutdown_realtime()

        print(
            "FastSign shutdown complete."
        )

app = FastAPI(title="FastSign API", lifespan=lifespan)

stripe.api_key = settings.STRIPE_SECRET_KEY

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8080", "http://172.21.0.1:8080"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = f"frame-ancestors 'self' {settings.FRONTEND_URL}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "You've reached our hourly safety limit to prevent spam. Please try again in an hour, or contact support if you need high-volume automated sending."}
    )


app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, custom_rate_limit_handler)

app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(templates.router)
app.include_router(billing.router)
app.include_router(admin.router)
app.include_router(support.router)