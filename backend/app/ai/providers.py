import json
import os
import re
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from app.ai.chatgpt import available


class ProviderUnavailable(Exception):
    pass


class Provider(Protocol):
    name: str
    model: str

    def infer(
        self, client: httpx.Client, instructions: str, data: str, schema: dict, limit: int
    ) -> str: ...


@dataclass(frozen=True)
class ChatCompletions:
    name: str
    model: str
    url: str
    key: str = ""

    def infer(
        self, client: httpx.Client, instructions: str, data: str, schema: dict, limit: int
    ) -> str:
        options = {}
        if self.name == "openrouter":
            options["provider"] = {
                "require_parameters": True,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
        response = client.post(
            self.url,
            headers={"Authorization": f"Bearer {self.key}"} if self.key else {},
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": data},
                ],
                "max_tokens": limit,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "result", "strict": True, "schema": schema},
                },
                **options,
            },
        )
        response.raise_for_status()
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ProviderUnavailable("Incomplete generation")
        return choice["message"]["content"]


@dataclass(frozen=True)
class Gemini:
    key: str
    billing_token: str
    name: str = "gemini"
    model: str = "gemini-3.1-flash-lite"

    def infer(
        self, client: httpx.Client, instructions: str, data: str, schema: dict, limit: int
    ) -> str:
        # Bind the billing check to the actual project that owns this API key.
        bearer = {"Authorization": f"Bearer {self.billing_token}"}
        lookup = client.get(
            "https://apikeys.googleapis.com/v2/keys:lookupKey",
            params={"keyString": self.key},
            headers=bearer,
        )
        lookup.raise_for_status()
        parent = lookup.json().get("parent", "")
        match = re.fullmatch(r"projects/([0-9]+)/locations/global", parent)
        if not match:
            raise ProviderUnavailable("Gemini key project could not be verified")
        billing = client.get(
            f"https://cloudbilling.googleapis.com/v1/projects/{match[1]}/billingInfo",
            headers=bearer,
        )
        billing.raise_for_status()
        if billing.json().get("billingEnabled") is not False:
            raise ProviderUnavailable("Gemini requires a project with billing disabled")

        response = client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            headers={"x-goog-api-key": self.key},
            json={
                "systemInstruction": {"parts": [{"text": instructions}]},
                "contents": [{"role": "user", "parts": [{"text": data}]}],
                "generationConfig": {
                    "maxOutputTokens": limit,
                    "responseMimeType": "application/json",
                    "responseJsonSchema": schema,
                },
            },
        )
        response.raise_for_status()
        candidate = response.json()["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ProviderUnavailable("Incomplete generation")
        return "".join(
            part["text"] for part in candidate["content"]["parts"] if not part.get("thought")
        )


def providers(session: Session | None = None, *, background: bool = False) -> list[Provider]:
    configured: list[Provider] = []
    if session is not None and (plan := available(session, background)):
        configured.append(plan)
    if key := os.getenv("OPENROUTER_API_KEY"):
        configured.append(
            ChatCompletions(
                name="openrouter",
                model="openrouter/free",
                url="https://openrouter.ai/api/v1/chat/completions",
                key=key,
            )
        )
    if (key := os.getenv("GEMINI_API_KEY")) and (token := os.getenv("GEMINI_BILLING_ACCESS_TOKEN")):
        configured.append(Gemini(key=key, billing_token=token))
    if url := os.getenv("LOCAL_INFERENCE_URL"):
        parts = urlsplit(url)
        if (
            parts.scheme in {"http", "https"}
            and parts.hostname in {"localhost", "127.0.0.1", "::1", "local-inference"}
            and not (
                parts.username or parts.password or parts.query or parts.fragment or parts.path
            )
        ):
            configured.append(
                ChatCompletions(
                    name="local",
                    model=os.getenv("LOCAL_INFERENCE_MODEL", "local"),
                    url=f"{url}/v1/chat/completions",
                )
            )
    return configured


def validate_payload(raw: str) -> dict:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Structured inference must return an object")
    return data
