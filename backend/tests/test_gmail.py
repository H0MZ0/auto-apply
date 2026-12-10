from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import gmail
from app.db import Base


def test_gmail_oauth_checks_owner_consumes_state_and_encrypts_tokens(monkeypatch):
    for key, value in {
        "GMAIL_CLIENT_ID": "fixture-client",
        "GMAIL_CLIENT_SECRET": "fixture-secret",
        "GMAIL_OWNER_EMAIL": "owner@example.org",
        "GMAIL_REDIRECT_URI": "http://localhost:8080/api/integrations/gmail/callback",
        "CREDENTIAL_ENCRYPTION_KEY": Fernet.generate_key().decode(),
    }.items():
        monkeypatch.setenv(key, value)

    def google(request):
        if request.url.host == "oauth2.googleapis.com":
            fields = parse_qs(request.content.decode())
            assert fields["grant_type"] == ["authorization_code"]
            assert len(fields["code_verifier"][0]) >= 43
            return httpx.Response(
                200,
                json={
                    "token_type": "Bearer",
                    "access_token": "fixture-access",
                    "refresh_token": "fixture-refresh",
                    "scope": " ".join(gmail.SCOPES),
                    "expires_in": 3600,
                },
            )
        assert request.url.path.endswith("/profile")
        assert request.headers["Authorization"] == "Bearer fixture-access"
        return httpx.Response(200, json={"emailAddress": "owner@example.org"})

    monkeypatch.setattr(
        gmail, "client", lambda: httpx.Client(transport=httpx.MockTransport(google))
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        auth = parse_qs(urlsplit(gmail.authorize(session)["url"]).query)
        assert auth["code_challenge_method"] == ["S256"]
        state = auth["state"][0]
        assert (
            gmail.callback(session, state=state, code="fixture")
            .headers["location"]
            .endswith("connected")
        )
        assert (
            gmail.callback(session, state=state, code="fixture")
            .headers["location"]
            .endswith("error")
        )
        row = session.get(gmail.GmailConnection, "gmail")
        assert b"fixture-access" not in row.ciphertext
        assert b"fixture-refresh" not in row.ciphertext
        assert gmail.access_token(session) == "fixture-access"


def test_controlled_self_test_requires_owner_target_and_live_opt_in(monkeypatch):
    monkeypatch.setenv("GMAIL_OWNER_EMAIL", "owner@example.org")
    monkeypatch.setenv("GMAIL_TEST_MAILBOX", "other@example.org")
    monkeypatch.setenv("DRY_RUN", "false")
    assert not gmail.self_test_enabled()
    monkeypatch.setenv("GMAIL_TEST_MAILBOX", "owner@example.org")
    assert gmail.self_test_enabled()
    monkeypatch.setenv("DRY_RUN", "true")
    assert not gmail.self_test_enabled()
