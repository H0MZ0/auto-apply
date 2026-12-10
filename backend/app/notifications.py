import os
import re
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import DateTime, String, Text, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.applications.models import Application, ApplicationEvent
from app.db import Base, get_engine
from app.discovery.matching import listing
from app.discovery.models import Posting, PostingReview
from app.discovery.service import distinct_postings
from app.operations import SystemEvent, record, router
from app.profile import Database, read_profile


class TelegramDelivery(Base):
    __tablename__ = "telegram_deliveries"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    message: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), index=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    telegram_id: Mapped[str | None] = mapped_column(String(100))


def config() -> tuple[str, str] | None:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_CHAT_ID", "")
    if re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token) and re.fullmatch(r"\d+", chat):
        return token, chat
    return None


def enqueue(session: Session, key: str, text: str) -> None:
    session.execute(
        insert(TelegramDelivery)
        .values(key=key, message=text[:3000], state="pending", changed_at=datetime.now(UTC))
        .on_conflict_do_nothing()
    )


def send_message(http: httpx.Client, token: str, chat: str, text: str) -> str:
    payload = http.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}},
    )
    payload.raise_for_status()
    response = payload.json()
    if response.get("ok") is not True or not isinstance(
        response.get("result", {}).get("message_id"), int
    ):
        raise ValueError("Telegram response did not confirm delivery")
    return str(response["result"]["message_id"])


def queue_recent(session: Session) -> None:
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    events = session.execute(
        select(ApplicationEvent, Application)
        .join(Application, Application.id == ApplicationEvent.application_id)
        .where(
            ApplicationEvent.created_at >= cutoff,
            ApplicationEvent.status.in_(
                ["submitted", "uncertain", "pending_review", "replied", "interview"]
            ),
        )
        .order_by(ApplicationEvent.id)
        .limit(200)
    )
    for event, app in events:
        enqueue(
            session,
            f"application-{event.id}",
            f"{app.company} · {app.title}\nApplication: {event.status.replace('_', ' ')}",
        )

    from app.inbox import InboxMessage

    for msg, company in session.execute(
        select(InboxMessage, Application.company)
        .join(Application)
        .where(
            InboxMessage.received_at >= cutoff,
            InboxMessage.kind.in_(
                ["acknowledgment", "interview", "assessment", "offer", "information", "bounce"]
            ),
        )
        .order_by(InboxMessage.received_at.desc())
        .limit(100)
    ):
        enqueue(
            session,
            f"inbox-{msg.gmail_id}",
            f"{company} · {msg.kind} · application #{msg.application_id}",
        )
    profile = read_profile(session)
    for posting in session.scalars(
        distinct_postings(candidates_only=True)
        .where(Posting.first_seen_at >= cutoff, Posting.active.is_(True))
        .order_by(Posting.id.desc())
        .limit(200)
    ):
        item = listing(posting, profile, session.get(PostingReview, posting.url_hash))
        if item.match.status == "eligible" and item.match.score >= 75:
            enqueue(
                session,
                f"match-{posting.url_hash}",
                f"Internship match {item.match.score}/100\n{item.job.title} at {item.job.source.company}",
            )
    for event in session.scalars(
        select(SystemEvent)
        .where(
            SystemEvent.created_at >= cutoff,
            SystemEvent.level == "error",
            SystemEvent.category != "telegram",
        )
        .order_by(SystemEvent.id.desc())
        .limit(15)
    ):
        enqueue(session, f"system-{event.id}", f"Internship Hunter alert\n{event.detail}")
    session.commit()


def deliver() -> None:
    credentials = config()
    if not credentials:
        return
    engine = get_engine()
    with Session(engine) as session, httpx.Client(timeout=15, trust_env=False) as http:
        expired = session.execute(
            update(TelegramDelivery)
            .where(
                TelegramDelivery.state == "sending",
                TelegramDelivery.changed_at < datetime.now(UTC) - timedelta(minutes=5),
            )
            .values(state="uncertain", changed_at=datetime.now(UTC))
        )
        if expired.rowcount:
            record(
                session,
                "telegram",
                "Interrupted notification delivery. Review Telegram before any manual resend.",
                level="warning",
            )
        session.commit()
        queue_recent(session)
        for _ in range(10):
            entry = session.scalar(
                select(TelegramDelivery)
                .where(
                    TelegramDelivery.state == "pending",
                )
                .order_by(TelegramDelivery.changed_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if entry is None:
                return
            key, message = entry.key, entry.message
            entry.state = "sending"
            entry.changed_at = datetime.now(UTC)
            session.commit()

            try:
                remote_id = send_message(http, *credentials, message)
            except (httpx.HTTPError, ValueError, AttributeError, TypeError):
                entry = session.get(TelegramDelivery, key)
                entry.state = "uncertain"
                entry.changed_at = datetime.now(UTC)
                record(
                    session,
                    "telegram",
                    "Notification delivery could not be confirmed",
                    level="warning",
                )
                session.commit()
                return
            entry = session.get(TelegramDelivery, key)
            entry.state = "sent"
            entry.telegram_id = remote_id
            entry.changed_at = datetime.now(UTC)
            session.commit()


@router.get("/telegram")
def notification_status(session: Database) -> dict:
    latest = session.scalar(
        select(TelegramDelivery)
        .where(
            TelegramDelivery.state == "sent",
        )
        .order_by(TelegramDelivery.changed_at.desc())
        .limit(1)
    )
    return {
        "configured": config() is not None,
        "last_sent_at": latest.changed_at if latest else None,
    }
