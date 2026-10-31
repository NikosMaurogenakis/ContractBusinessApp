
import hmac, os, secrets, time
from fastapi import HTTPException, Request, Response
from jose import JWTError, jwt
from redis import Redis, RedisError
import pyotp
from app.core.config import settings

ADMIN_COOKIE = "fastsign_admin_stepup"
ADMIN_IDLE_SECONDS = 600
ADMIN_MAX_SECONDS = 1800

cache = Redis.from_url(
    os.getenv("REDIS_URL", "redis://redis:6379/0"),
    decode_responses=True, socket_connect_timeout=1, socket_timeout=1
)

def is_admin_user(user):
    admin_id = (settings.SUPER_ADMIN_USER_ID or "").strip()
    admin_email = (settings.SUPER_ADMIN_EMAIL or "").strip().casefold()
    return bool(admin_id and admin_email and str(user.id) == admin_id and user.email.casefold() == admin_email)

def _base_session(request: Request):
    try:
        claims = jwt.decode(request.cookies.get("fastsign_token", ""), settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if claims.get("type") != "session": raise ValueError("Wrong session type")
        return int(claims["iat"]), int(claims["sv"])
    except (JWTError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Admin session expired")

def verify_totp_once(user, code: str) -> bool:
    secret = (settings.SUPER_ADMIN_TOTP_SECRET or "").strip().replace(" ", "")
    if not secret:
        raise HTTPException(status_code=503, detail="Administrator MFA is not configured")

    try:
        totp = pyotp.TOTP(secret)
        step = int(time.time()) // 30
        matching_step = next((n for n in (step, step - 1, step + 1)
                              if hmac.compare_digest(totp.at(n * 30), code)), None)
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail="Invalid administrator MFA configuration")

    if matching_step is None: return False

    try:
        return bool(cache.set(f"fastsign:admin:totp-used:{user.id}:{matching_step}", "1", nx=True, ex=120))
    except RedisError:
        raise HTTPException(status_code=503, detail="Admin authentication temporarily unavailable")

def issue_admin_session(request: Request, response: Response, user):
    login_iat, version = _base_session(request)
    now = int(time.time())
    session_id = secrets.token_urlsafe(32)
    claims = {
        "type": "admin-stepup", "sub": str(user.id), "sv": version,
        "login_iat": login_iat, "jti": session_id,
        "iat": now, "exp": now + ADMIN_MAX_SECONDS
    }
    token = jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

    try:
        cache.setex(f"fastsign:admin:session:{session_id}", ADMIN_IDLE_SECONDS, str(user.id))
    except RedisError:
        raise HTTPException(status_code=503, detail="Admin authentication temporarily unavailable")

    response.set_cookie(ADMIN_COOKIE, token, httponly=True, secure=True,
                        samesite="strict", max_age=ADMIN_MAX_SECONDS, path="/")

def assert_admin_session(request: Request, user):
    try:
        claims = jwt.decode(request.cookies.get(ADMIN_COOKIE, ""), settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        login_iat, version = _base_session(request)

        if (claims.get("type") != "admin-stepup" or claims.get("sub") != str(user.id)
            or int(claims["sv"]) != version or int(claims["login_iat"]) != login_iat
            or not isinstance(claims.get("jti"), str) or len(claims["jti"]) < 32):
            raise ValueError("Invalid admin session")

    except (JWTError, KeyError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Admin unlock required")

    try:
        if cache.getex(f"fastsign:admin:session:{claims['jti']}", ex=ADMIN_IDLE_SECONDS) != str(user.id):
            raise HTTPException(status_code=401, detail="Admin unlock required")
    except RedisError:
        raise HTTPException(status_code=503, detail="Admin authentication temporarily unavailable")
