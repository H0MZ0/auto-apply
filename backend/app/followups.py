import os
import re
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app import gmail
from app.applications.delivery import (
    DeliveryPolicy,
    check_gates,
    control,
    reserve_dispatch,
    send_and_verify,
)
from app.applications.models import Application
from app.applications.readiness import current_listing
from app.applications.tracking import append_event
from app.db import Base, get_engine
from app.discovery.eligibility import fold
from app.discovery.models import Posting
from app.documents import Document, templates
from app.inbox import InboxMessage
from app.notifications import config as telegram_config
from app.notifications import enqueue
from app.operations import record
from app.profile import Database, ProfileModel, read_profile

router = APIRouter(prefix="/api/followups", tags=["follow-ups"])
FollowUpState = Literal["ready", "handled", "dismissed", "sending", "uncertain", "accepted"]


class FollowUp(Base):
    __tablename__ = "followups"

    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"), primary_key=True
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    subject: Mapped[str] = mapped_column(String(240))
    body: Mapped[str] = mapped_column(Text)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_id: Mapped[str | None] = mapped_column(String(200))
    state: Mapped[FollowUpState] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FollowUpView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    application_id: int
    due_at: datetime
    subject: str
    body: str
    state: FollowUpState


class FollowUpChange(ProfileModel):
    state: Literal["handled", "dismissed"]


def followup_days() -> int:
    try:
        return min(60, max(3, int(os.getenv("FOLLOWUP_AFTER_DAYS", "7"))))
    except ValueError:
        return 7


def draft_followup(item: Application, name: str, language: str) -> tuple[str, str]:
    title, company = " ".join(item.title.split()), " ".join(item.company.split())
    language = "fr" if language == "fr" else "en"
    prefix = "Suivi de candidature" if language == "fr" else "Application follow-up"
    template = templates.get_template(f"followup_{language}.txt")
    return f"{prefix} - {title}"[:200], template.render(
        title=title, company=company, name=name
    ).strip()


def business_due(start: datetime, days: int) -> datetime:
    due = start.astimezone(ZoneInfo("Africa/Casablanca"))
    while days:
        due += timedelta(days=1)
        if due.weekday() < 5:
            days -= 1
    return due


def prepare_due(session: Session) -> int:
    delay = timedelta(days=followup_days())
    now = datetime.now(UTC)
    cutoff = now - delay
    profile = read_profile(session)
    name = next(
        (fact.value for fact in profile.facts if fact.kind == "name" and fact.verified), None
    )
    if not name:
        return 0
    entries = session.scalars(
        select(Application)
        .outerjoin(FollowUp, FollowUp.application_id == Application.id)
        .where(
            Application.status == "submitted",
            ~select(InboxMessage.gmail_id)
            .where(InboxMessage.application_id == Application.id)
            .exists(),
            Application.gmail_thread_id.is_not(None),
            Application.submitted_at <= cutoff,
            Application.last_inbox_sync_at >= now - timedelta(minutes=30),
            FollowUp.application_id.is_(None),
        )
        .order_by(Application.submitted_at)
        .limit(100)
        .with_for_update(of=Application, skip_locked=True)
    ).all()
    count = 0
    for item in entries:
        due = business_due(item.submitted_at, followup_days())
        posting = session.get(Posting, item.posting_id) if item.posting_id else None
        if (
            due > now
            or not item.recipient
            or re.search(r"no[._-]?reply|donotreply", item.recipient, re.I)
        ):
            continue
        if not posting or re.search(
            r"do not (?:contact|follow up)|no follow[ -]?ups?|ne pas relancer|sans relance",
            fold(posting.internship().description),
        ):
            continue
        document = session.get(Document, item.email_id) if item.email_id else None
        subject, body = draft_followup(item, name, document.language if document else "en")
        stored = session.scalar(
            insert(FollowUp)
            .values(
                application_id=item.id,
                due_at=due,
                subject=subject,
                body=body,
                state="ready",
            )
            .on_conflict_do_nothing()
            .returning(FollowUp.application_id)
        )
        if stored:
            count += 1
            if telegram_config():
                enqueue(
                    session,
                    f"followup-{item.id}",
                    f"Follow-up draft ready for {item.company} · {item.title}",
                )
    if count:
        record(session, "followup", f"Prepared {count} application follow-up drafts")
    session.commit()
    return count


def scheduled_followups() -> None:
    engine = get_engine()
    with Session(engine) as session:
        for row in session.scalars(
            select(FollowUp)
            .where(
                FollowUp.state == "sending",
                FollowUp.attempted_at < datetime.now(UTC) - timedelta(minutes=5),
            )
            .with_for_update(skip_locked=True)
        ):
            row.state = "uncertain"
            record(
                session,
                "followup",
                f"Interrupted follow-up #{row.application_id}. Check Gmail Sent.",
                level="warning",
            )
        session.commit()
        prepare_due(session)
        if (
            not automatic_followups()
            or DeliveryPolicy.load().dry_run
            or not control(session).auto_authorized
        ):
            return
        queue = [f.application_id for f in list_followups(session)][:10]
    for app_id in queue:
        try:
            with Session(engine) as session:
                send_followup(app_id, session, automatic=True)
        except HTTPException as exc:
            if exc.status_code in {403, 429, 503}:
                break


def daily_summary() -> None:
    if not telegram_config():
        return
    zone = ZoneInfo("Africa/Casablanca")
    now = datetime.now(zone)
    cutoff = now - timedelta(days=1)
    with Session(get_engine()) as session:
        submitted = session.scalar(
            select(func.count())
            .select_from(Application)
            .where(
                Application.submitted_at >= cutoff,
            )
        )
        review = session.scalar(
            select(func.count())
            .select_from(Application)
            .where(Application.status == "pending_review")
        )
        followups = session.scalar(
            select(func.count())
            .select_from(FollowUp)
            .join(Application)
            .where(
                FollowUp.state == "ready",
                Application.status == "submitted",
                ~select(InboxMessage.gmail_id)
                .where(InboxMessage.application_id == Application.id)
                .exists(),
            )
        )
        enqueue(
            session,
            f"daily-{now.date()}",
            f"Internship Hunter daily summary\nSubmitted in the last 24h: {submitted}\nApplications awaiting review: {review}\nFollow-up drafts: {followups}",
        )
        session.commit()


@router.get("")
def list_followups(session: Database) -> list[FollowUpView]:
    statement = (
        select(FollowUp)
        .join(Application)
        .where(
            FollowUp.state == "ready",
            Application.status == "submitted",
            ~select(InboxMessage.gmail_id)
            .where(InboxMessage.application_id == Application.id)
            .exists(),
        )
        .order_by(FollowUp.due_at)
        .limit(100)
    )
    return [FollowUpView.model_validate(row) for row in session.scalars(statement)]


@router.post("/{application_id}/status")
def mark_followup(application_id: int, value: FollowUpChange, session: Database) -> FollowUpView:
    row = session.get(FollowUp, application_id, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Follow-up draft not found")
    if row.state != "ready":
        raise HTTPException(409, "Follow-up has already been closed")
    row.state = value.state
    record(
        session, "followup", f"Owner marked application {application_id} follow-up as {value.state}"
    )
    session.commit()
    return FollowUpView.model_validate(row)


def automatic_followups() -> bool:
    return os.getenv("AUTO_FOLLOWUP_ENABLED", "false").lower() == "true"


def send_followup(app_id: int, session: Session, *, automatic: bool):
    policy = DeliveryPolicy.load()
    check_gates(policy, control(session), automatic=automatic)
    item = session.get(Application, app_id)
    row = session.get(FollowUp, app_id)
    if (
        not item
        or not row
        or row.state != "ready"
        or item.status != "submitted"
        or not item.gmail_message_id
        or not item.gmail_thread_id
    ):
        raise HTTPException(409, "A verified initial submission and a ready follow-up are required")
    if automatic and (item.manual_only or not automatic_followups()):
        raise HTTPException(403, "Automatic follow-up is disabled for this application")
    original_id, thread_id, recipient = item.gmail_message_id, item.gmail_thread_id, item.recipient
    try:
        token = gmail.access_token(session)
        owner = gmail.GmailConfig.load().owner_email
        with gmail.client() as http:
            thread = gmail.api_get(
                http,
                token,
                f"threads/{thread_id}",
                format="metadata",
                metadataHeaders=["To", "Subject", "Message-ID"],
            )
        messages = thread.get("messages", [])
        # Require the sole initial sent message. Any reply, another outbound or an unrecognized thread requires owner review.
        if (
            thread.get("id") != thread_id
            or len(messages) != 1
            or messages[0]["id"] != original_id
            or "SENT" not in messages[0]["labelIds"]
        ):
            raise HTTPException(409, "Thread changed. Review the latest mailbox state.")
        headers = {h["name"].casefold(): h["value"] for h in messages[0]["payload"]["headers"]}
        if [v.casefold() for _, v in getaddresses([headers["to"]])] != [
            recipient.casefold()
        ] or not re.fullmatch(r"<[^<>\s]{1,220}>", headers["message-id"]):
            raise HTTPException(409, "Original message or recipient could not be verified")
    except (
        gmail.GmailUnavailable,
        httpx.HTTPError,
        TypeError,
        KeyError,
        AttributeError,
        ValueError,
    ) as exc:
        raise HTTPException(503, "Gmail thread evidence unavailable") from exc

    check_gates(policy, control(session, lock=True), automatic=automatic)
    item = session.get(Application, app_id, with_for_update=True, populate_existing=True)
    row = session.get(FollowUp, app_id, with_for_update=True, populate_existing=True)
    if (
        row.state != "ready"
        or row.due_at > datetime.now(UTC)
        or item.status != "submitted"
        or item.gmail_thread_id != thread_id
        or item.recipient != recipient
        or (automatic and item.manual_only)
    ):
        raise HTTPException(409, "Follow-up no longer ready")
    viewed = current_listing(session, item.posting_id)
    if (
        (automatic and viewed.match.score < policy.minimum_score)
        or re.search(r"no[._-]?reply|donotreply", recipient, re.I)
        or re.search(
            r"do not (?:contact|follow up)|no follow[ -]?ups?|ne pas relancer|sans relance",
            fold(viewed.job.description),
        )
    ):
        raise HTTPException(422, "Follow-up policy requires manual review")
    if session.scalar(
        select(InboxMessage.gmail_id).where(InboxMessage.application_id == app_id).limit(1)
    ):
        raise HTTPException(409, "An employer message has already been recorded")
    profile = read_profile(session)
    name = next((f.value for f in profile.facts if f.verified and f.kind == "name"), None)
    original = session.get(Document, item.email_id)
    if (
        not name
        or not original
        or draft_followup(item, name, original.language) != (row.subject, row.body)
    ):
        raise HTTPException(409, "Candidate facts or follow-up draft changed")
    message = EmailMessage()
    message["To"] = recipient
    message["From"] = owner
    message["Message-ID"] = f"<ih-followup-{app_id}-{item.url_hash[:24]}@internship-hunter.invalid>"
    message["References"] = message["In-Reply-To"] = headers["message-id"]
    message["Subject"] = "Re: " + " ".join(headers["subject"].split())[:180]
    message.set_content(row.body)
    if not reserve_dispatch(session, policy.daily_limit, item.company):
        raise HTTPException(429, "Daily delivery limit reached")
    row.attempted_at = datetime.now(UTC)
    row.state = "sending"
    append_event(session, item, "followup", "Reserved one follow-up attempt")
    session.commit()
    try:
        with gmail.client() as http:
            mid, _ = send_and_verify(http, token, message, thread=thread_id)
    except (
        gmail.GmailUnavailable,
        httpx.HTTPError,
        TypeError,
        AttributeError,
        KeyError,
        ValueError,
    ):
        row.state = "uncertain"
        append_event(
            session,
            item,
            "followup",
            "Follow-up unconfirmed. Inspect Gmail Sent before further action.",
        )
    else:
        row.provider_id = mid
        row.state = "accepted"
        append_event(
            session,
            item,
            "followup",
            f"Verified follow-up Sent copy {mid}. Recipient delivery unknown.",
        )
    session.commit()
    return FollowUpView.model_validate(row)


@router.post("/{application_id}/send")
def approve_followup(application_id: int, session: Database) -> FollowUpView:
    return send_followup(application_id, session, automatic=False)
