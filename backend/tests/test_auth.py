import asyncio

import httpx

from app.auth import Credentials, check_password, password_hash
from app.db import get_session
from app.main import app


def test_password_hash_preserves_exact_whitespace_and_verifies_without_plaintext():
    password = " a sufficiently long test passphrase "
    value = Credentials(password=password)
    encoded = password_hash(password)
    assert password not in encoded
    assert check_password(value.password, encoded)
    assert not check_password(password.strip(), encoded)
    assert not check_password(password, "malformed")


def test_protected_api_rejects_unknown_host_and_public_only_health(monkeypatch):
    monkeypatch.setenv("APP_ORIGIN", "https://internships.example.org")

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://internships.example.org"
        ) as client:
            denied = await client.get("/api/profile")
            bad_host = await client.get("/api/profile", headers={"Host": "elsewhere.example.org"})
            health = await client.get("/api/health")
            return denied, bad_host, health

    denied, bad_host, health = asyncio.run(request())
    assert denied.status_code == 401
    assert bad_host.status_code == 400
    assert health.status_code == 200
    assert health.headers["Cache-Control"] == "no-store"


def test_local_alias_accepts_only_same_host_origin_and_port(monkeypatch):
    monkeypatch.setenv("APP_ORIGIN", "http://localhost:8080")
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: None)

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8080"
        ) as client:
            alias = await client.get("/api/auth/session")
            rejected_port = await client.get(
                "/api/auth/session", headers={"Host": "127.0.0.1:9000"}
            )
            rejected_origin = await client.post(
                "/api/auth/login", headers={"Origin": "http://localhost:8080"}, json={}
            )
            correct_origin = await client.post(
                "/api/auth/login", headers={"Origin": "http://127.0.0.1:8080"}, json={}
            )
            return [
                response.status_code
                for response in (alias, rejected_port, rejected_origin, correct_origin)
            ]

    assert asyncio.run(request()) == [401, 400, 403, 422]
