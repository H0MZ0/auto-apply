from app.applications.models import Application
from app.followups import draft_followup, followup_days


def test_followup_uses_confirmed_company_title_and_language(monkeypatch):
    monkeypatch.setenv("FOLLOWUP_AFTER_DAYS", "2")
    assert followup_days() == 3
    app = Application(company="Example", title="Stage\nbackend")
    subject, body = draft_followup(app, "Alex Example", "fr")
    assert subject == "Suivi de candidature - Stage backend"
    assert "Alex Example" in body
    assert "Example" in body


def test_followup_excludes_weekends():
    from datetime import UTC, datetime

    from app.followups import business_due

    friday = datetime(2026, 12, 4, 12, tzinfo=UTC)
    assert business_due(friday, 7).date().isoformat() == "2026-12-15"
