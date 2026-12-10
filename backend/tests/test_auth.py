import asyncio

import httpx

from app.auth import Credentials, check_password, password_hash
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
