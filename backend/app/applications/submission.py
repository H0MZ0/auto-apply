from email import policy
from email.message import EmailMessage
from hashlib import sha256

from fastapi import HTTPException
from pydantic import EmailStr, Field, HttpUrl
from sqlalchemy.orm import Session

from app.applications.models import Application
from app.applications.readiness import current_listing
from app.applications.tracking import ApplicationView, get_application, move, router
from app.discovery.models import Posting
from app.discovery.revisions import digest
from app.documents import Document, Draft
from app.profile import Database, ProfileModel, read_profile


class Preparation(ProfileModel):
    cv_id: int = Field(gt=0)
    email_id: int = Field(gt=0)
    recipient: EmailStr
    evidence_url: HttpUrl
    published_recipient_confirmed: bool


class Preview(ProfileModel):
    application_id: int
    mail_to: EmailStr
    subject: str
    body: str
    attachment: str
    message_sha256: str
    dry_run: bool = True


def application_materials(session: Session, item: Application) -> tuple[Document, Draft]:
    if not item.posting_id or not item.recipient or not item.recipient_evidence:
        raise HTTPException(422, "Verify the recruitment destination and choose an internship")
    cv = session.get(Document, item.cv_id) if item.cv_id else None
    email = session.get(Document, item.email_id) if item.email_id else None
    profile = read_profile(session)
    posting = session.get(Posting, item.posting_id)
    if posting is None or posting.url_hash != item.url_hash:
        raise HTTPException(409, "The source URL changed after this application was created")
    if (
        cv is None
        or email is None
        or cv.kind != "cv"
        or cv.content_type != "application/pdf"
        or not cv.content.startswith(b"%PDF-")
        or email.kind != "email"
        or email.content_type != "application/json"
        or cv.posting_id != item.posting_id
        or email.posting_id != item.posting_id
        or cv.profile_revision != profile.revision
        or email.profile_revision != profile.revision
        or cv.source_revision != posting.revision()
        or email.source_revision != posting.revision()
        or cv.language != email.language
    ):
        raise HTTPException(
            422, "Choose a current CV and email for this listing in the same language"
        )
    try:
        draft = Draft.model_validate_json(email.content)
    except ValueError as exc:
        raise HTTPException(422, "Application email is invalid") from exc
    return cv, draft


def package_digest(item: Application, listing) -> str:
    return digest(
        [
            item.cv_id,
            item.email_id,
            item.recipient,
            item.recipient_evidence,
            listing.source_revision,
            listing.verification.model_dump(mode="json") if listing.verification else None,
        ]
    )


def message_reference(item: Application) -> str:
    return f"<ih-{item.id}-{item.url_hash[:24]}@internship-hunter.invalid>"


def build_message(
    item: Application, cv: Document, draft: Draft, *, sender: str | None = None
) -> EmailMessage:
    message = EmailMessage(policy=policy.SMTP)
    message["To"] = item.recipient
    if sender:
        message["From"] = sender
    message["Subject"] = draft.subject
    message["Message-ID"] = message_reference(item)
    message.set_content(draft.body)
    message.add_attachment(
        cv.content, maintype="application", subtype="pdf", filename=f"CV-{cv.language}.pdf"
    )
    boundary = sha256(f"{item.id}:{cv.id}:{item.email_id}".encode()).hexdigest()
    message.set_boundary(f"ih-{boundary}")
    return message


@router.put("/{application_id}/prepare")
def prepare(application_id: int, request: Preparation, session: Database) -> ApplicationView:
    item = get_application(session, application_id, lock=True)
    if item.status not in {"draft", "pending_review", "dry_run"}:
        raise HTTPException(409, "This application cannot be changed")
    url = request.evidence_url
    if (
        not request.published_recipient_confirmed
        or url.scheme != "https"
        or url.username
        or url.password
    ):
        raise HTTPException(
            422, "Confirm a published recruiting address and provide its HTTPS evidence"
        )
    item.prepared_by_worker = False
    item.package_key = item.approved_package = item.queue_reason = item.next_attempt_at = None
    item.cv_id = request.cv_id
    item.email_id = request.email_id
    item.recipient = request.recipient
    item.recipient_evidence = str(url)
    application_materials(session, item)
    move(
        session,
        item,
        "pending_review",
        "owner",
        "Owner confirmed published recipient and selected document versions",
    )
    session.commit()
    return ApplicationView.model_validate(item)


@router.post("/{application_id}/approve")
def approve(application_id: int, session: Database) -> ApplicationView:
    item = get_application(session, application_id, lock=True)
    if item.status not in {"pending_review", "dry_run"}:
        raise HTTPException(409, "This application is not awaiting approval")
    application_materials(session, item)
    item.approved_package = package_digest(item, current_listing(session, item.posting_id))
    move(
        session, item, "approved", "owner", "Owner approved this application and document versions"
    )
    session.commit()
    return ApplicationView.model_validate(item)


@router.post("/{application_id}/dry-run")
def dry_run(application_id: int, session: Database) -> Preview:
    item = get_application(session, application_id, lock=True)
    if item.status not in {"pending_review", "approved", "dry_run"}:
        raise HTTPException(409, "This application is not prepared for a dry run")
    cv, draft = application_materials(session, item)
    message = build_message(item, cv, draft)
    result = Preview(
        application_id=item.id,
        mail_to=item.recipient,
        subject=draft.subject,
        body=draft.body,
        attachment=next(message.iter_attachments()).get_filename(),
        message_sha256=sha256(message.as_bytes()).hexdigest(),
    )
    if item.status != "dry_run":
        move(
            session,
            item,
            "dry_run",
            "owner",
            "Validated and built the email with its attachment in dry run",
        )
        session.commit()
    return result
