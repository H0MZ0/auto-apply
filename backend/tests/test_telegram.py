import json

import httpx

from app.notifications import config, send_message


def test_telegram_uses_plain_text_private_chat_and_returns_remote_evidence(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:fixture")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "456")
    expected = config()
    assert expected

    def handler(request):
        assert request.url.host == "api.telegram.org"
        payload = json.loads(request.content)
        assert payload == {
            "chat_id": "456",
            "text": "<b>fixture</b>",
            "link_preview_options": {"is_disabled": True},
        }
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert send_message(client, *expected, "<b>fixture</b>") == "9"
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")
    assert config() is None
