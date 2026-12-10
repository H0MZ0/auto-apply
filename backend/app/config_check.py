"""Validate production configuration without logging any values."""

import base64
import os
from urllib.parse import urlsplit


def validate() -> None:
    secret = os.getenv("POSTGRES_PASSWORD", "")
    if len(secret) < 24 or len(set(secret)) < 8:
        raise ValueError("Configure a generated PostgreSQL password (24 or more characters)")
    fields = os.getenv("OWNER_PASSWORD_HASH", "").split(":")
    if len(fields) != 3 or fields[0] != "scrypt":
        raise ValueError("Generate an owner password hash using python -m app.auth")
    try:
        sizes = [len(base64.b64decode(s, altchars=b"-_", validate=True)) for s in fields[1:]]
    except ValueError:
        sizes = []
    if sizes != [16, 64]:
        raise ValueError("Invalid owner password hash format")
    origin = urlsplit(os.getenv("APP_ORIGIN", ""))
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username
        or origin.path
        or origin.fragment
        or origin.query
    ):
        raise ValueError("Configure the public HTTPS origin")


if __name__ == "__main__":
    validate()
