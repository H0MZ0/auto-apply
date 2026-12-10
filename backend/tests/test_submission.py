from email import policy
from email.parser import BytesParser

from app.applications.models import Application
from app.applications.submission import build_message
from app.documents import Document, Draft


def test_dry_run_email_is_stable_and_contains_one_intended_recipient_and_pdf():
    application = Application(
        id=25, url_hash="x" * 64, email_id=123, recipient="careers@example.org"
    )
    cv = Document(id=99, content=b"%PDF-test\n", language="fr")
    draft = Draft(subject="Candidature - stage", body="Bonjour, voici ma candidature.")
    first = build_message(application, cv, draft).as_bytes()
    assert first == build_message(application, cv, draft).as_bytes()
    parsed = BytesParser(policy=policy.default).parsebytes(first)
    assert parsed["To"].addresses[0].addr_spec == "careers@example.org"
    assert len(parsed["To"].addresses) == 1
    (attachment,) = parsed.iter_attachments()
    assert attachment.get_payload(decode=True) == cv.content
    assert parsed["Message-ID"].startswith("<ih-25-")
