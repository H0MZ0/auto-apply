import pytest

from app.discovery.email_import import EmailImport, parse_recruitment_email


def test_import_email_retains_unverified_provenance_and_stable_identity():
    value = EmailImport(
        original="From: Careers <careers@example.org>\nSubject: Backend internship\n"
        "Message-ID: <test@example.org>\nContent-Type: text/html\n\n<p>Build Python APIs.</p>",
        company="Example",
        url="https://example.org/careers/123",
    )
    job = parse_recruitment_email(value)
    assert job.title == "Backend internship"
    assert job.description == "Build Python APIs."
    assert job.paid is None
    assert "careers@example.org" in job.evidence["email_from"]
    assert job.external_id == parse_recruitment_email(value).external_id


def test_import_rejects_an_empty_message():
    value = EmailImport(original="Subject: Empty\n\n", company="Example", url="https://example.org")
    with pytest.raises(ValueError):
        parse_recruitment_email(value)
