import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.ai import chatgpt as cg


@pytest.fixture
def flow(monkeypatch):
    monkeypatch.setenv("APP_ORIGIN", "http://127.0.0.1:8080")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    engine = create_engine("sqlite://")
    cg.Account.__table__.create(engine)
    cg.Installation.__table__.create(engine)
    with Session(engine) as session:
        yield session


def browser(cookie="fixture"):
    return Request(
        {
            "type": "http",
            "headers": [
                (b"cookie", ("internship_owner=" + cookie).encode()),
                (b"origin", b"http://127.0.0.1:8080"),
            ],
        }
    )


def begin(session, account=None):
    url = cg.authorize(cg.Selection(account=account), browser(), session)["url"]
    assert url.startswith(cg.AUTHORIZE + "?")
    return {key: value[0] for key, value in parse_qs(urlsplit(url).query).items()}


def test_approved_connection_and_analysis(flow, monkeypatch):
    params = begin(flow)
    row = flow.get(cg.Installation, 1)
    pending = cg.unpack(row.pending)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(pending["verifier"].encode()).digest())
    assert params["code_challenge"] == challenge.decode().rstrip("=")
    assert params["client_id"] == cg.BOOTSTRAP and params["ext_agent_host_id"].startswith(
        "urn:uuid:"
    )
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    account = "oaiapp_fixture"
    requests = []

    def handle(request):
        requests.append(request.url.path)
        if str(request.url) == cg.TOKEN:
            form = parse_qs(request.content.decode())
            assert form["client_id"] == [account] and form["resource"] == [cg.RESOURCE]
            grant = {
                "access_token": "fixture-access",
                "refresh_token": "fixture-renew",
                "expires_in": 3600,
                "scope": cg.SCOPES,
                "token_type": "Bearer",
            }
            if form["grant_type"] == ["authorization_code"]:
                assert form["code_verifier"] == [pending["verifier"]]
                grant["id_token"] = jwt.encode(
                    {
                        "aud": account,
                        "iss": cg.ISSUER,
                        "sub": "fixture",
                        "exp": int(time.time()) + 180,
                        "nonce": params["nonce"],
                    },
                    private,
                    algorithm="RS256",
                    headers={"kid": "test"},
                )
            else:
                assert form["refresh_token"] == ["fixture-renew"]
                grant.update(access_token="renewed", refresh_token="replacement")
            return httpx.Response(200, json=grant)
        if request.url.path.endswith("jwks.json"):
            return httpx.Response(200, json={"keys": [public | {"kid": "test"}]})
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"slug": "hidden", "visibility": "hide"},
                        {"slug": "fixture-model", "display_name": "Fixture", "visibility": "list"},
                    ]
                },
            )
        if request.url.path.endswith("/responses"):
            body = json.loads(request.content)
            assert request.headers["Authorization"] == "Bearer renewed"
            assert body["store"] is False and body["stream"] and body["model"] == "fixture-model"
            return httpx.Response(
                200,
                text='data: {"type":"response.output_text.delta","delta":"{}"}\n\ndata: {"type":"response.completed"}\n\n',
            )
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(200, json={"revocation_endpoint": cg.ISSUER + "/revoke"})
        assert request.url.path == "/revoke"
        assert parse_qs(request.content.decode())["token"] == ["replacement"]
        return httpx.Response(200)

    monkeypatch.setattr(cg, "http", lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    assert (
        cg.callback(browser("other"), flow, params["state"], "code", account)
        .headers["location"]
        .endswith("expired")
    )
    assert not requests
    assert (
        cg.callback(browser(), flow, params["state"], "code", account)
        .headers["location"]
        .endswith("connected")
    )
    assert (
        cg.callback(browser(), flow, params["state"], "code", account)
        .headers["location"]
        .endswith("expired")
    )
    assert not cg.available(flow, False)
    assert cg.status(flow)["models"] == {"fixture-model": "Fixture"}
    cg.permissions(
        cg.Permissions(included_only_confirmed=True, scheduled=False, model="fixture-model"), flow
    )
    assert not cg.available(flow, True)
    saved = flow.get(cg.Account, account)
    assert b"fixture-access" not in saved.grant
    saved.grant = cg.seal(cg.unpack(saved.grant) | {"expires": 0})
    flow.commit()
    with cg.http() as client:
        assert cg.available(flow, False).infer(client, "Match", "{}", {}, 50) == "{}"
    assert cg.unpack(saved.grant)["refresh_token"] == "replacement"
    cg.permissions(
        cg.Permissions(included_only_confirmed=True, scheduled=True, model="fixture-model"), flow
    )
    assert cg.available(flow, True)
    second = begin(flow, account)
    assert (
        second["client_id"] == account
        and second["ext_agent_host_id"] == params["ext_agent_host_id"]
    )
    assert "agent_name_hint" not in second and second["state"] != params["state"]
    assert (
        cg.callback(browser(), flow, second["state"], "code", "oaiapp_other")
        .headers["location"]
        .endswith("invalid")
    )
    assert cg.disconnect(flow)["revoked"] and not cg.available(flow, False)
    assert not saved.grant


def test_ineligible_or_declined(flow, monkeypatch):
    params = begin(flow)
    assert (
        cg.callback(browser(), flow, params["state"], error="access_denied")
        .headers["location"]
        .endswith("declined")
    )
    monkeypatch.setenv("APP_ORIGIN", "https://example.org")
    assert cg.status(flow)["origin"] is None
    with pytest.raises(HTTPException):
        begin(flow)
    with pytest.raises(ValueError):
        cg.read_grant({"scope": "openid"}, {})


def test_signature_nonce_and_incomplete_stream(flow, monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key())) | {"kid": "test"}
    token = jwt.encode(
        {
            "aud": "fixture",
            "iss": cg.ISSUER,
            "exp": int(time.time()) + 60,
            "sub": "test",
            "nonce": "wrong",
        },
        private,
        algorithm="RS256",
        headers={"kid": "test"},
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"keys": [jwk]}))
    ) as client:
        with pytest.raises(ValueError, match="Identity"):
            cg.identity(client, token, "fixture", "expected")
    provider = cg.PlanProvider(flow, "id", "model", False)
    monkeypatch.setattr(provider, "access", lambda client: "fixture")
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, text='data: {"type":"response.incomplete"}\n')
        )
    ) as client:
        with pytest.raises(ValueError, match="Incomplete"):
            provider.infer(client, "Match", "{}", {}, 60)
