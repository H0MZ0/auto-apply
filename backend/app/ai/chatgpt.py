"""Owner-authorized ChatGPT plan usage for a local installation."""

import base64
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import JSON, CheckConstraint, ForeignKey, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.auth import COOKIE, public_origin
from app.db import Base
from app.profile import Database

router = APIRouter(prefix="/api/integrations/chatgpt", tags=["integrations"])
ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
RESOURCE = "https://api.openai.com/v1"
CALLBACK = "/api/integrations/chatgpt/callback"
BOOTSTRAP = "dynamic_agent_client"
PLAN = {"offline_access", "resource.invoke", "chatgpt.tokens.use.direct"}
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"


class Installation(Base):
    __tablename__ = "chatgpt_installation"
    __table_args__ = (CheckConstraint("id = 1", name="chatgpt_singleton"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    host: Mapped[str]
    active: Mapped[str | None] = mapped_column(ForeignKey("chatgpt_accounts.client_id"))
    pending: Mapped[bytes | None]
    enabled: Mapped[bool] = mapped_column(default=False)
    scheduled: Mapped[bool] = mapped_column(default=False)


class Account(Base):
    __tablename__ = "chatgpt_accounts"
    client_id: Mapped[str] = mapped_column(primary_key=True)
    subject: Mapped[str]
    label: Mapped[str]
    grant: Mapped[bytes | None]
    models: Mapped[dict] = mapped_column(JSON)
    selected: Mapped[str]


def local_origin() -> str | None:
    url = urlsplit(public_origin())
    if url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}:
        return "http://127.0.0.1" + (f":{url.port}" if url.port and url.port != 80 else "")
    return None


def cipher() -> Fernet:
    try:
        return Fernet(os.environ["CREDENTIAL_ENCRYPTION_KEY"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            503, "Configure a stable CREDENTIAL_ENCRYPTION_KEY on the server."
        ) from exc


def seal(value: dict) -> bytes:
    return cipher().encrypt(json.dumps(value).encode())


def unpack(value: bytes, ttl: int | None = None) -> dict:
    return json.loads(cipher().decrypt(value, ttl=ttl))


def locked(session: Session) -> Installation:
    return session.scalars(
        select(Installation)
        .where(Installation.id == 1)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def browser(request: Request) -> str:
    return hashlib.sha256(request.cookies[COOKIE].encode()).hexdigest()


def http() -> httpx.Client:
    return httpx.Client(timeout=12, trust_env=False, follow_redirects=False)


@router.get("")
def status(session: Database) -> dict:
    origin = local_origin()
    try:
        cipher()
        configured = True
    except HTTPException:
        configured = False
    row = session.get(Installation, 1)
    account = session.get(Account, row.active) if row and row.active else None
    return {
        "origin": origin,
        "configured": configured,
        "accounts": [
            {"id": a.client_id, "label": a.label} for a in session.scalars(select(Account))
        ],
        "active": row.active if row else None,
        "connected": bool(account and account.grant),
        "enabled": bool(row and row.enabled),
        "scheduled": bool(row and row.scheduled),
        "worker_enabled": os.getenv("AI_BACKGROUND_ENABLED", "false").lower() == "true",
        "models": account.models if account else {},
        "model": account.selected if account else "",
    }


class Selection(BaseModel):
    account: str | None = Field(default=None, max_length=200)


@router.post("/authorize")
def authorize(value: Selection, request: Request, session: Database) -> dict:
    origin = local_origin()
    if not origin or request.headers.get("origin") != origin:
        raise HTTPException(409, "Start sign-in from the local 127.0.0.1 Settings page.")
    cipher()
    session.execute(insert(Installation).values(id=1, host=uuid4().urn).on_conflict_do_nothing())
    row = locked(session)
    account = session.get(Account, value.account) if value.account else None
    if value.account and not account:
        raise HTTPException(404, "Unknown saved registration.")
    if row.active and row.active != value.account:
        raise HTTPException(409, "Disconnect the current account before switching.")
    verifier = secrets.token_urlsafe(48)
    args = {
        "response_type": "code",
        "scope": SCOPES,
        "resource": RESOURCE,
        "client_id": value.account or BOOTSTRAP,
        "ext_agent_host_id": row.host,
        "redirect_uri": origin + CALLBACK,
        "state": secrets.token_urlsafe(32),
        "nonce": secrets.token_urlsafe(32),
        "code_challenge_method": "S256",
        "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("="),
    }
    if account is None:
        args["agent_name_hint"] = "Internship Hunter AI"
    elif account.grant:
        args["id_token_hint"] = unpack(account.grant)["id_token"]
    else:
        args["prompt"] = "consent"
    row.pending = seal(
        {k: args[k] for k in ("client_id", "state", "nonce", "redirect_uri")}
        | {"verifier": verifier, "browser": browser(request)}
    )
    session.commit()
    return {"url": AUTHORIZE + "?" + urlencode(args)}


def identity(client: httpx.Client, token: str, audience: str, nonce: str) -> dict:
    keys = client.get(ISSUER + "/.well-known/jwks.json")
    keys.raise_for_status()
    kid = jwt.get_unverified_header(token)["kid"]
    jwk = next(
        (k for k in keys.json()["keys"] if k.get("kid") == kid and k.get("kty") == "RSA"), None
    )
    if jwk is None:
        raise ValueError("Unknown signing key")
    claims = jwt.decode(
        token,
        jwt.PyJWK.from_dict(jwk, algorithm="RS256").key,
        algorithms=["RS256"],
        audience=audience,
        issuer=ISSUER,
        options={"require": ["exp", "sub", "nonce", "aud", "iss"]},
    )
    if claims["nonce"] != nonce or claims.get("azp", audience) != audience:
        raise ValueError("Identity does not match the request")
    return claims


def read_grant(data: dict, previous: dict) -> dict:
    scopes = data.get("scope", previous.get("scope", ""))
    if not PLAN.issubset(scopes.split()) or data["token_type"].lower() != "bearer":
        raise ValueError("Plan permission missing")
    now = time.time()
    earliest = data.get("earliest_refresh_at", 0)
    if isinstance(earliest, str) and not earliest.isdigit():
        earliest = datetime.fromisoformat(earliest).timestamp()
    if not all(isinstance(data.get(k), str) and data[k] for k in ("access_token", "refresh_token")):
        raise ValueError("Incomplete token exchange")
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "expires": now + int(data["expires_in"]),
        "earliest": float(earliest or 0),
        "scope": scopes,
        "id_token": data.get("id_token", previous.get("id_token")),
    }


def catalog(client: httpx.Client, token: str) -> dict:
    response = client.get(RESOURCE + "/models", headers={"Authorization": "Bearer " + token})
    response.raise_for_status()
    return {
        m["slug"]: m.get("display_name") or m["slug"]
        for m in response.json()["models"]
        if m.get("visibility") == "list" and m.get("slug")
    }


@router.get("/callback")
def callback(
    request: Request,
    session: Database,
    state: str = "",
    code: str = "",
    client_id: str = "",
    error: str = "",
) -> RedirectResponse:
    def finish(outcome: str) -> RedirectResponse:
        return RedirectResponse("/settings?chatgpt=" + outcome, status_code=303)

    if not local_origin() or not session.get(Installation, 1):
        return finish("expired")
    row = locked(session)
    try:
        pending = unpack(row.pending or b"", ttl=600)
    except InvalidToken:
        return finish("expired")
    if (
        not secrets.compare_digest(pending["state"].encode(), state.encode())
        or pending["browser"] != browser(request)
        or pending["redirect_uri"] != local_origin() + CALLBACK
    ):
        return finish("expired")
    row.pending = None
    # The installation lock serializes callbacks, disconnect, and reauthorization.
    # Errors commit the consumed verifier without replacing the existing registration.
    try:
        issued = client_id or pending["client_id"]
        if error:
            return finish("declined")
        if (
            not code
            or not re.fullmatch(r"oaiapp_[A-Za-z0-9_-]{1,190}", issued)
            or (pending["client_id"] != BOOTSTRAP and pending["client_id"] != issued)
        ):
            return finish("invalid")
        with http() as client:
            response = client.post(
                TOKEN,
                data={
                    "grant_type": "authorization_code",
                    "client_id": issued,
                    "code": code,
                    "code_verifier": pending["verifier"],
                    "redirect_uri": pending["redirect_uri"],
                    "resource": RESOURCE,
                },
            )
            response.raise_for_status()
            data = response.json()
            claims = identity(client, data["id_token"], issued, pending["nonce"])
            account = session.get(Account, issued)
            if account and account.subject != claims["sub"]:
                return finish("invalid")
            grant = None
            models = {}
            if PLAN.issubset(data.get("scope", "").split()):
                grant = read_grant(data, {})
                try:
                    models = catalog(client, grant["access_token"])
                except httpx.HTTPError:
                    # Keep the valid registration on a temporary catalog failure.
                    pass
        if not account:
            account = Account(client_id=issued, subject=claims["sub"])
            session.add(account)
        account.label = claims.get("email") or issued
        account.grant, account.models = seal(grant) if grant else None, models
        account.selected = next(iter(models), "")
        session.flush()
        row.active, row.enabled, row.scheduled = issued, False, False
        return finish("connected" if grant else "permission_missing")
    except (httpx.HTTPError, jwt.PyJWTError, KeyError, ValueError, TypeError):
        return finish("failed")
    finally:
        session.commit()


class Permissions(BaseModel):
    included_only_confirmed: bool
    scheduled: bool
    model: str = Field(max_length=200)


@router.put("/permissions")
def permissions(value: Permissions, session: Database) -> dict:
    if not local_origin() or not session.get(Installation, 1):
        raise HTTPException(409, "Connect your local account first.")
    row = locked(session)
    account = session.get(Account, row.active) if row.active else None
    if (
        not account
        or not account.grant
        or (value.included_only_confirmed and value.model not in account.models)
    ):
        raise HTTPException(409, "Connect an account with an available model.")
    row.enabled = value.included_only_confirmed
    row.scheduled = row.enabled and value.scheduled
    if value.model in account.models:
        account.selected = value.model
    session.commit()
    return {"enabled": row.enabled}


@router.post("/disconnect")
def disconnect(session: Database) -> dict:
    if not session.get(Installation, 1):
        return {"revoked": True}
    row = locked(session)
    account = session.get(Account, row.active) if row.active else None
    revoked = True
    if account and account.grant:
        try:
            with http() as client:
                discovery = client.get(ISSUER + "/.well-known/openid-configuration")
                discovery.raise_for_status()
                endpoint = discovery.json()["revocation_endpoint"]
                if (
                    urlsplit(endpoint).netloc != "auth.openai.com"
                    or urlsplit(endpoint).scheme != "https"
                ):
                    raise ValueError("Untrusted issuer endpoint")
                client.post(
                    endpoint,
                    data={
                        "token": unpack(account.grant)["refresh_token"],
                        "client_id": account.client_id,
                        "token_type_hint": "refresh_token",
                    },
                ).raise_for_status()
        except (httpx.HTTPError, KeyError, ValueError, InvalidToken, HTTPException):
            revoked = False
        account.grant = None
    row.active, row.pending, row.enabled, row.scheduled = None, None, False, False
    session.commit()
    return {"revoked": revoked}


def available(session: Session, background: bool):
    if not local_origin():
        return None
    row = session.get(Installation, 1)
    if not row or not row.enabled or (background and not row.scheduled) or not row.active:
        return None
    account = session.get(Account, row.active)
    if account and account.grant and account.selected:
        return PlanProvider(session, account.client_id, account.selected, background)
    return None


class PlanProvider:
    name = "chatgpt"

    def __init__(self, session: Session, registration: str, model: str, background: bool):
        self.session = session
        self.registration = registration
        self.model = model
        self.background = background

    def access(self, client: httpx.Client) -> str:
        row = locked(self.session)
        try:
            account = self.session.get(Account, self.registration, populate_existing=True)
            if (
                row.active != self.registration
                or not row.enabled
                or (self.background and not row.scheduled)
                or not account
                or not account.grant
                or account.selected != self.model
            ):
                raise ValueError("ChatGPT permission changed")
            grant = unpack(account.grant)
            now = time.time()
            if now >= max(grant["expires"] - 90, grant["earliest"]):
                response = client.post(
                    TOKEN,
                    data={
                        "client_id": account.client_id,
                        "resource": RESOURCE,
                        "grant_type": "refresh_token",
                        "refresh_token": grant["refresh_token"],
                    },
                )
                if response.status_code in {400, 401, 403}:
                    reason = response.json().get("error")
                    if isinstance(reason, dict):
                        reason = reason.get("code")
                    if reason in {
                        "invalid_grant",
                        "invalid_refresh_token",
                        "token_expired",
                        "refresh_token_expired",
                        "refresh_token_invalidated",
                        "refresh_token_reused",
                    }:
                        account.grant = None
                        row.enabled = row.scheduled = False
                response.raise_for_status()
                grant = read_grant(response.json(), grant)
                account.grant = seal(grant)
            if now >= grant["expires"]:
                raise ValueError("ChatGPT token expired")
            return grant["access_token"]
        except (HTTPException, InvalidToken) as exc:
            raise ValueError("Cannot unlock ChatGPT credentials") from exc
        finally:
            self.session.commit()

    def infer(
        self, client: httpx.Client, instructions: str, data: str, schema: dict, limit: int
    ) -> str:
        headers = {"Authorization": "Bearer " + self.access(client)}
        payload = {
            "model": self.model,
            "store": False,
            "stream": True,
            "instructions": instructions
            + " Return only JSON matching this schema: "
            + json.dumps(schema),
            "input": [{"role": "user", "content": data}],
        }
        deadline = time.monotonic() + 65
        parts = []
        length = 0
        with client.stream(
            "POST", RESOURCE + "/responses", json=payload, headers=headers
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if time.monotonic() > deadline:
                    raise ValueError("ChatGPT response deadline exceeded")
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                if event["type"] == "response.output_text.delta":
                    delta = event["delta"]
                    length += len(delta.encode())
                    if length > limit:
                        raise ValueError(
                            "ChatGPT output exceeds the configured conservative byte bound"
                        )
                    parts.append(delta)
                elif event["type"] == "response.completed":
                    return "".join(parts)
                elif event["type"] in {"response.incomplete", "response.failed", "error"}:
                    break
        raise ValueError("Incomplete ChatGPT response")
