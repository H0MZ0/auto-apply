import json

import httpx
import pytest

from app.ai.providers import ChatCompletions, Gemini, ProviderUnavailable, validate_payload


def test_openrouter_uses_only_free_router_and_explicit_price_caps():
    def handler(request):
        body = json.loads(request.content)
        assert request.url.host == "openrouter.ai"
        assert body["model"] == "openrouter/free"
        assert body["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0}
        assert body["max_tokens"] == 100
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"score": 55}'},
                    }
                ]
            },
        )

    provider = ChatCompletions(
        "openrouter", "openrouter/free", "https://openrouter.ai/api/v1/chat/completions", "fixture"
    )
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = provider.infer(client, "Match", "Python", {}, 100)
    assert validate_payload(result) == {"score": 55}


def test_gemini_never_sends_inference_to_a_billing_enabled_project():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "apikeys.googleapis.com":
            return httpx.Response(200, json={"parent": "projects/123/locations/global"})
        if request.url.host == "cloudbilling.googleapis.com":
            assert request.url.path == "/v1/projects/123/billingInfo"
            return httpx.Response(200, json={"billingEnabled": True})
        pytest.fail("Inference should have been blocked")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ProviderUnavailable):
            Gemini(key="fixture", billing_token="fixture").infer(client, "Match", "Python", {}, 100)
    assert len(calls) == 2
