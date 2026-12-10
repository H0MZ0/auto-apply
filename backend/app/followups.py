import os
import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.applications.models import Application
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
FollowUpState = Literal["ready", "handled", "dismissed"]


class FollowUp(Base):
    __tablename__ = "followups"

    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"), primary_key=True
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    subject: Mapped[str] = mapped_column(String(240))
    body: Mapped[str] = mapped_column(Text)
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
    with Session(get_engine()) as session:
        prepare_due(session)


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
