import base64
import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import DateTime, LargeBinary, String, delete
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db import Base
from app.profile import Database

GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = {
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
}
router = APIRouter(prefix="/api/integrations/gmail", tags=["integrations"])


class GmailUnavailable(Exception):
    pass


class GmailConnection(Base):
    __tablename__ = "gmail_connections"

    provider: Mapped[str] = mapped_column(String(24), primary_key=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    alert_label_id: Mapped[str | None] = mapped_column(String(100))


class OAuthState(Base):
    __tablename__ = "oauth_states"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    verifier: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


@dataclass(frozen=True, repr=False)
class GmailConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    owner_email: str
    cipher: Fernet

    @classmethod
    def load(cls) -> "GmailConfig":
        try:
            config = cls(
                os.environ["GMAIL_CLIENT_ID"],
                os.environ["GMAIL_CLIENT_SECRET"],
                os.environ["GMAIL_REDIRECT_URI"],
                os.environ["GMAIL_OWNER_EMAIL"].strip().casefold(),
                Fernet(os.environ["CREDENTIAL_ENCRYPTION_KEY"]),
            )
            url = httpx.URL(config.redirect_uri)
        except (KeyError, ValueError, httpx.InvalidURL) as exc:
            raise GmailUnavailable("Gmail OAuth is not configured") from exc
        if (
            not all((config.client_id, config.client_secret, config.owner_email, url.host))
            or url.path != "/api/integrations/gmail/callback"
            or url.query
            or url.fragment
            or url.userinfo
            or (
                url.scheme != "https"
                and not (url.scheme == "http" and url.host in {"localhost", "127.0.0.1"})
            )
        ):
            raise GmailUnavailable("Gmail OAuth configuration is invalid")
        return config


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def authorization_url(config: GmailConfig, state: str, verifier: str) -> str:
    pkce = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
        {
            "client_id": config.client_id,
            "redirect_uri": config.redirect_uri,
            "response_type": "code",
            "scope": " ".join(sorted(SCOPES)),
            "state": state,
            "code_challenge": pkce,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
            "login_hint": config.owner_email,
        }
    )


def client() -> httpx.Client:
    return httpx.Client(timeout=20, trust_env=False, follow_redirects=False)


def api_get(http: httpx.Client, access_token: str, path: str, **params) -> dict:
    response = http.get(
        f"{GMAIL_API}/{path}",
        params=params,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    response.raise_for_status()
    value = response.json()
    if not isinstance(value, dict):
        raise GmailUnavailable("Invalid Gmail response")
    return value


def _token_exchange(http: httpx.Client, config: GmailConfig, **grant) -> dict:
    response = http.post(
        TOKEN_URL,
        data={
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            **grant,
        },
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("token_type", "").casefold() != "bearer" or not payload.get("access_token"):
        raise GmailUnavailable("Invalid Gmail token response")
    if "scope" in payload and not SCOPES.issubset(set(payload["scope"].split())):
        raise GmailUnavailable("Gmail send and read permissions are required")
    expires_in = int(payload["expires_in"])
    if not 0 < expires_in <= 86400:
        raise GmailUnavailable("Invalid Gmail token expiry")
    payload["expires_at"] = (datetime.now(UTC) + timedelta(seconds=expires_in)).isoformat()
    return payload


def _encrypt(config: GmailConfig, payload: dict) -> bytes:
    return config.cipher.encrypt(json.dumps(payload).encode())


def access_token(session: Session) -> str:
    try:
        config = GmailConfig.load()
        row = session.get(GmailConnection, "gmail", with_for_update=True)
        if row is None:
            raise GmailUnavailable("Connect Gmail first")
        payload = json.loads(config.cipher.decrypt(row.ciphertext))
        if payload["owner_email"] != config.owner_email:
            raise GmailUnavailable("Reconnect the configured Gmail account")
        if datetime.fromisoformat(payload["expires_at"]) <= datetime.now(UTC) + timedelta(
            seconds=60
        ):
            with client() as http:
                refreshed = _token_exchange(
                    http, config, grant_type="refresh_token", refresh_token=payload["refresh_token"]
                )
            payload.update(refreshed)
            row.ciphertext = _encrypt(config, payload)
            row.updated_at = datetime.now(UTC)
        session.commit()
        return payload["access_token"]
    except (httpx.HTTPError, InvalidToken, KeyError, ValueError, TypeError) as exc:
        session.rollback()
        raise GmailUnavailable("Gmail access could not be refreshed") from exc


@router.get("")
def status(session: Database) -> dict[str, bool]:
    try:
        GmailConfig.load()
    except GmailUnavailable:
        return {"configured": False, "connected": False}
    return {
        "configured": True,
        "connected": session.get(GmailConnection, "gmail") is not None,
        "self_test_enabled": self_test_enabled(),
    }


@router.post("/authorize")
def authorize(session: Database) -> dict[str, str]:
    try:
        config = GmailConfig.load()
    except GmailUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    now = datetime.now(UTC)
    session.execute(delete(OAuthState).where(OAuthState.expires_at <= now))
    session.add(
        OAuthState(
            digest=_digest(state),
            verifier=config.cipher.encrypt(verifier.encode()),
            expires_at=now + timedelta(minutes=10),
        )
    )
    session.commit()
    return {"url": authorization_url(config, state, verifier)}


@router.get("/callback", include_in_schema=False)
def callback(
    session: Database,
    state: str = "",
    code: str = "",
) -> RedirectResponse:
    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", state) or len(code) > 4096:
        return RedirectResponse("/settings?gmail=error", status_code=303, headers=headers)
    pending = session.scalar(
        delete(OAuthState)
        .where(
            OAuthState.digest == _digest(state),
            OAuthState.expires_at > datetime.now(UTC),
        )
        .returning(OAuthState.verifier)
    )
    session.commit()
    if not pending or not code:
        return RedirectResponse("/settings?gmail=error", status_code=303, headers=headers)
    try:
        config = GmailConfig.load()
        with client() as http:
            payload = _token_exchange(
                http,
                config,
                grant_type="authorization_code",
                code=code,
                redirect_uri=config.redirect_uri,
                code_verifier=config.cipher.decrypt(pending).decode(),
            )
            if not payload.get("refresh_token") or not payload.get("scope"):
                raise GmailUnavailable("Gmail consent did not grant durable access")
            actual = api_get(http, payload["access_token"], "profile")["emailAddress"].casefold()
            if actual != config.owner_email:
                raise GmailUnavailable("Selected Gmail account does not match the owner")
        payload["owner_email"] = actual
        session.merge(
            GmailConnection(
                provider="gmail", ciphertext=_encrypt(config, payload), updated_at=datetime.now(UTC)
            )
        )
        session.commit()
    except (GmailUnavailable, httpx.HTTPError, InvalidToken, KeyError, ValueError, TypeError):
        session.rollback()
        return RedirectResponse("/settings?gmail=error", status_code=303, headers=headers)
    return RedirectResponse("/settings?gmail=connected", status_code=303, headers=headers)


@router.post("/disconnect")
def disconnect(session: Database) -> dict[str, bool]:
    row = session.get(GmailConnection, "gmail", with_for_update=True)
    if row is None:
        return {"connected": False}
    try:
        config = GmailConfig.load()
        payload = json.loads(config.cipher.decrypt(row.ciphertext))
        with client() as http:
            response = http.post(
                "https://oauth2.googleapis.com/revoke",
                data={
                    "token": payload["refresh_token"],
                },
            )
            if response.status_code != 400 or response.json().get("error") != "invalid_token":
                response.raise_for_status()
    except (
        GmailUnavailable,
        httpx.HTTPError,
        InvalidToken,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:
        raise HTTPException(503, "Gmail revocation could not be confirmed") from exc
    session.delete(row)
    session.execute(delete(OAuthState))
    session.commit()
    return {"connected": False}


@router.post("/check")
def check_grant(session: Database) -> dict:
    try:
        token = access_token(session)
        with client() as http:
            owner = api_get(http, token, "profile")["emailAddress"]
        if owner.casefold() != GmailConfig.load().owner_email:
            raise GmailUnavailable("Wrong mailbox")
    except (KeyError, GmailUnavailable, httpx.HTTPError, ValueError, TypeError) as exc:
        raise HTTPException(
            503, "Check server OAuth configuration and reconnect the owner mailbox."
        ) from exc
    return {"verified": True}


def self_test_enabled() -> bool:
    target = os.getenv("GMAIL_TEST_MAILBOX", "").strip().casefold()
    return bool(
        target
        and target == os.getenv("GMAIL_OWNER_EMAIL", "").strip().casefold()
        and os.getenv("DRY_RUN", "true").lower() == "false"
    )


@router.post("/self-test")
def self_test(session: Database) -> dict:
    from email.message import EmailMessage
    from email.utils import make_msgid

    from sqlalchemy import func, select

    from app.applications.delivery import control, send_and_verify
    from app.operations import SystemEvent, record

    if not self_test_enabled():
        raise HTTPException(
            403, "Configure the owner test mailbox and explicitly enable live delivery"
        )
    try:
        config = GmailConfig.load()
        token = access_token(session)
    except GmailUnavailable as exc:
        raise HTTPException(503, "Reconnect the configured test mailbox") from exc
    if control(session, lock=True).paused:
        raise HTTPException(403, "Delivery is paused")
    recent = session.scalar(
        select(func.count())
        .select_from(SystemEvent)
        .where(
            SystemEvent.category == "gmail_self_test",
            SystemEvent.created_at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    if recent:
        raise HTTPException(
            409, "A test was already attempted in the last 24 hours. Inspect the owner mailbox."
        )
    message = EmailMessage()
    message["From"] = message["To"] = config.owner_email
    message["Subject"] = "Internship Hunter owner mailbox test"
    message["Message-ID"] = make_msgid(domain="internship-hunter.invalid")
    message.set_content("Controlled owner mailbox delivery check.")
    record(session, "gmail_self_test", f"Reserved owner test {message['Message-ID']}")
    session.commit()
    try:
        with client() as http:
            mid, _ = send_and_verify(http, token, message)
    except (
        httpx.HTTPError,
        GmailUnavailable,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as exc:
        record(
            session,
            "gmail_self_test",
            "Test delivery unconfirmed. Inspect the owner mailbox.",
            level="warning",
        )
        session.commit()
        raise HTTPException(502, "Test delivery uncertain. Inspect the owner mailbox.") from exc
    record(session, "gmail_self_test", f"Verified owner mailbox Sent copy {mid}")
    session.commit()
    return {"accepted": True}
