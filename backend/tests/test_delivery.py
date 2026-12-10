import httpx
import pytest
from fastapi import HTTPException

from app.applications.delivery import DeliveryPolicy, check_gates, send_and_verify
from app.applications.models import Application, ApplicationControl
from app.applications.submission import build_message
from app.documents import Document, Draft


def test_delivery_fails_closed_for_defaults_and_requires_explicit_activation(monkeypatch):
    for key in ("DRY_RUN", "AUTO_APPLY_ENABLED", "AUTO_APPLY_MIN_SCORE", "AUTO_APPLY_DAILY_LIMIT"):
        monkeypatch.delenv(key, raising=False)
    assert DeliveryPolicy.load() == DeliveryPolicy(True, False, 90, 10)
    flags = ApplicationControl(id=1, paused=False, auto_authorized=False)
    with pytest.raises(HTTPException):
        check_gates(DeliveryPolicy.load(), flags, automatic=False)
    with pytest.raises(HTTPException):
        check_gates(DeliveryPolicy(False, True, 90, 10), flags, automatic=True)
    flags.auto_authorized = True
    check_gates(DeliveryPolicy(False, True, 90, 10), flags, automatic=True)
    flags.paused = True
    with pytest.raises(HTTPException):
        check_gates(DeliveryPolicy(False, True, 90, 10), flags, automatic=True)


def test_gmail_send_requires_matching_sent_evidence():
    draft = Draft(subject="Application", body="I am applying.")
    app = Application(id=1, url_hash="x" * 64, email_id=2, recipient="careers@example.org")
    message = build_message(app, Document(id=1, language="en", content=b"%PDF-"), draft)
    methods = []

    def simulate_gmail(request):
        methods.append(request.method)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "msg1", "threadId": "thread1"})
        return httpx.Response(
            200,
            json={
                "id": "msg1",
                "threadId": "thread1",
                "labelIds": ["SENT"],
                "payload": {
                    "headers": [
                        {"name": "Message-ID", "value": str(message["Message-ID"])},
                        {"name": "To", "value": "careers@example.org"},
                    ]
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(simulate_gmail)) as client:
        assert send_and_verify(client, "fixture", message) == ("msg1", "thread1")
    assert methods == ["POST", "GET"]


@pytest.mark.parametrize(
    "text",
    [
        "Send your CV to no-reply@example.org.",
        "Do not send your CV to careers@example.org.",
        "Send your CV to jobs@example.org or careers@example.org.",
        "Send your CV to careers@thirdparty.example.",
    ],
)
def test_resolver_requires_one_published_employer_destination(text):
    from app.applications.destination import resolve_destination

    assert resolve_destination(text, "example.org")[0] is None


def test_destination_keeps_source_quote():
    from app.applications.destination import resolve_destination

    quote = "Envoyez votre candidature à stages@example.org"
    assert resolve_destination(quote + ".", "example.org") == ("stages@example.org", quote)
