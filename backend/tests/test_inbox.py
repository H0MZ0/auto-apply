from app.inbox import alert_listings, classify


def test_reply_classification_stays_conservative():
    assert classify("Interview invitation", "Let's schedule your interview.") == "interview"
    assert classify("Re: application", "We are unable to offer you an interview.") == "rejection"
    assert classify("Candidature", "Merci pour votre candidature.") == "reply"
    assert classify("Invitation à un entretien", "Bonjour") == "interview"


def test_alert_import_uses_known_ats_hosts_without_following_redirects():
    message = b"""Subject: Job alert
From: alerts@example.org
Content-Type: text/html

<p><a href="https://example.org/redirect">Redirect</a>
<a href="https://job-boards.greenhouse.io/example/jobs/123">Backend Intern</a></p>
"""
    (item,) = alert_listings(message)
    assert item.company == "example"
    assert item.url.host == "job-boards.greenhouse.io"
    assert "Subject: Backend Intern" in item.original


def test_digest_keeps_jobs_separate_and_retains_an_unsupported_link_for_review():
    unsupported = []
    raw = b"""Subject: New internships
Content-Type: text/html

<p>Other position pays 4,000 MAD.</p>
<a href="https://jobs.ashbyhq.com/acme/one">Backend internship</a>
<a href="https://jobs.lever.co/other/two">QA internship</a>
<a href="https://example.org/announcement">More opportunities</a>
"""
    jobs = alert_listings(raw, unsupported)
    assert len(jobs) == 2 and unsupported
    assert all("4,000" not in j.original for j in jobs)


def test_platform_alerts_become_canonical_vacancy_suggestions():
    raw = b"""Subject: New internships
Content-Type: text/html

<a href="https://www.linkedin.com/comm/jobs/view/backend-intern-4312345678/?trackingId=x">Backend Intern</a>
<a href="https://www.linkedin.com/jobs/view/4312345678/">Backend Intern</a>
<a href="https://ma.indeed.com/rc/clk?jk=a123456789abcdef&amp;tracking=x">Stage Data</a>
<a href="https://www.stagiaires.ma/stage-emploi-maroc/8264-offre-de-stage-ia?ref=x">Stage IA</a>
<a href="https://www.linkedin.com.example.net/jobs/view/4312345678/">Spoof</a>
<a href="https://ma.indeed.com/redirect?next=https://example.org">Redirect</a>
"""
    vacancies = {}
    assert alert_listings(raw, vacancies=vacancies) == []
    assert vacancies == {
        "https://www.linkedin.com/jobs/view/4312345678/": ("LinkedIn", "Backend Intern"),
        "https://ma.indeed.com/viewjob?jk=a123456789abcdef": ("Indeed", "Stage Data"),
        "https://www.stagiaires.ma/stage-emploi-maroc/8264-offre-de-stage-ia": (
            "Stagiaires.ma",
            "Stage IA",
        ),
    }


def test_alert_label_setting_overrides_environment(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.inbox import selected_alert_label

    monkeypatch.setenv("GMAIL_ALERT_LABEL_ID", "Label_123")
    session = Mock()
    session.get.return_value = SimpleNamespace(alert_label_id=None)
    assert selected_alert_label(session) == "Label_123"
    session.get.return_value.alert_label_id = "Label_456"
    assert selected_alert_label(session) == "Label_456"
    session.get.return_value.alert_label_id = ""
    assert selected_alert_label(session) == ""


def test_gmail_platform_alert_is_saved_once_as_a_suggestion(monkeypatch):
    import base64
    from datetime import UTC, datetime

    import httpx
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session

    from app import gmail
    from app.discovery.leads import FeedCursor, Lead
    from app.inbox import AlertImport, collect_alerts

    engine = create_engine("sqlite://")
    for record in (gmail.GmailConnection, FeedCursor, Lead, AlertImport):
        record.__table__.create(engine)
    calls = []
    raw = base64.urlsafe_b64encode(
        b"Subject: Internship alert\nContent-Type: text/html\n\n"
        b'<a href="https://www.linkedin.com/jobs/view/4312345678/">Python Intern</a>'
    ).decode()

    def fixture_get(client, token, path, **params):
        calls.append(path)
        if path == "messages":
            assert params["labelIds"] == "Label_456"
            return {"messages": [{"id": "test-alert"}]}
        assert path == "messages/test-alert" and params == {"format": "raw"}
        return {"raw": raw}

    monkeypatch.setattr(gmail, "api_get", fixture_get)
    with Session(engine) as session, httpx.Client() as http:
        session.add(
            gmail.GmailConnection(
                provider="gmail",
                ciphertext=b"fixture",
                updated_at=datetime.now(UTC),
                alert_label_id="Label_456",
            )
        )
        session.commit()
        assert collect_alerts(session, http, "fixture") == 1
        assert collect_alerts(session, http, "fixture") == 0
        (lead,) = session.scalars(select(Lead)).all()
        assert (lead.origin, lead.title) == ("LinkedIn", "Python Intern")
    assert calls == ["messages", "messages/test-alert", "messages"]
