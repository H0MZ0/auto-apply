import base64
import getpass
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import scrypt, sha256
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, String, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, Session, mapped_column
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from app.db import Base, get_engine
from app.profile import Database

router = APIRouter(prefix="/api/auth", tags=["auth"])
COOKIE = "internship_owner"
SESSION_DURATION = timedelta(hours=12)
OPEN_PATHS = {"/api/health", "/api/ready", "/api/auth/login"}
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "[::1]")


class OwnerSession(Base):
    __tablename__ = "owner_sessions"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    key_version: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class LoginWindow(Base):
    __tablename__ = "login_windows"

    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    attempts: Mapped[int]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=256)


def public_origin() -> str:
    return os.getenv("APP_ORIGIN", "http://localhost:8080").rstrip("/")


def origin_for_host(host: str) -> str | None:
    origin = public_origin()
    configured = urlsplit(origin)
    if host == configured.netloc.casefold():
        return origin
    if configured.scheme == "http" and configured.hostname in {"localhost", "127.0.0.1", "::1"}:
        port = f":{configured.port}" if configured.port not in {None, 80} else ""
        if host in {name + port for name in LOOPBACK_HOSTS}:
            return f"http://{host}"
    return None


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024)
    return f"scrypt:{base64.urlsafe_b64encode(salt).decode()}:{base64.urlsafe_b64encode(digest).decode()}"


def check_password(password: str, encoded: str) -> bool:
    try:
        scheme, salt, _ = encoded.split(":")
        raw_salt = base64.urlsafe_b64decode(salt)
        return (
            scheme == "scrypt"
            and len(raw_salt) == 16
            and hmac.compare_digest(password_hash(password, raw_salt), encoded)
        )
    except (ValueError, TypeError):
        return False


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def _session_exists(token: str) -> bool:
    if len(token) != 43 or not (password := os.getenv("OWNER_PASSWORD_HASH")):
        return False
    with Session(get_engine()) as session:
        row = session.get(OwnerSession, _digest(token))
        return bool(
            row and row.expires_at > datetime.now(UTC) and row.key_version == _digest(password)
        )


async def owner_middleware(request: Request, call_next):
    path = request.url.path
    if not (path == "/api" or path.startswith("/api/")):
        return await call_next(request)
    if path not in {"/api/ready", "/api/health"}:
        origin = origin_for_host(request.headers.get("host", "").casefold())
        if origin is None:
            return JSONResponse({"detail": "Unknown application host"}, status_code=400)
        if (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and request.headers.get("origin") != origin
        ):
            return JSONResponse(
                {"detail": "Request origin must match the application"}, status_code=403
            )
    if path not in OPEN_PATHS:
        try:
            authenticated = await run_in_threadpool(
                _session_exists, request.cookies.get(COOKIE, "")
            )
        except SQLAlchemyError:
            return JSONResponse({"detail": "Session storage unavailable"}, status_code=503)
        if not authenticated:
            return JSONResponse({"detail": "Sign in as the owner"}, status_code=401)
        request.state.owner_authenticated = True
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@router.post("/login")
def login(value: Credentials, response: Response, session: Database) -> dict[str, bool]:
    encoded = os.getenv("OWNER_PASSWORD_HASH", "")
    if not encoded:
        raise HTTPException(503, "Configure the owner password hash")
    now = datetime.now(UTC)
    window = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    attempt = insert(LoginWindow).values(window_start=window, attempts=1)
    allowed = session.scalar(
        attempt.on_conflict_do_update(
            index_elements=[LoginWindow.window_start],
            set_={"attempts": LoginWindow.attempts + 1},
            where=LoginWindow.attempts < 12,
        ).returning(LoginWindow.attempts)
    )
    session.commit()
    if allowed is None:
        raise HTTPException(429, "Too many sign-in attempts. Try again later.")
    if not check_password(value.password, encoded):
        raise HTTPException(401, "Incorrect password")
    session.execute(delete(OwnerSession).where(OwnerSession.expires_at <= now))
    session.execute(delete(LoginWindow).where(LoginWindow.window_start < now - timedelta(days=1)))
    token = secrets.token_urlsafe(32)
    session.add(
        OwnerSession(
            digest=_digest(token), key_version=_digest(encoded), expires_at=now + SESSION_DURATION
        )
    )
    session.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_DURATION.total_seconds()),
        secure=public_origin().startswith("https://"),
        httponly=True,
        samesite="lax",
        path="/",
    )
    return {"authenticated": True}


@router.get("/session")
def status() -> dict[str, bool]:
    return {"authenticated": True}


@router.post("/logout")
def logout(request: Request, response: Response, session: Database) -> dict[str, bool]:
    session.execute(
        delete(OwnerSession).where(OwnerSession.digest == _digest(request.cookies[COOKIE]))
    )
    session.commit()
    response.delete_cookie(
        COOKIE, secure=public_origin().startswith("https://"), httponly=True, samesite="lax"
    )
    return {"authenticated": False}


if __name__ == "__main__":
    password = getpass.getpass("Owner password (minimum 14 characters): ")
    if not 14 <= len(password) <= 256 or password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords must match and contain 14 to 256 characters")
    print(password_hash(password))
