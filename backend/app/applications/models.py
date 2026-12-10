from datetime import date, datetime
from typing import Literal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

Status = Literal[
    "draft",
    "pending_review",
    "approved",
    "dry_run",
    "sending",
    "submitted",
    "uncertain",
    "replied",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
]


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','pending_review','approved','dry_run','sending','submitted',"
            "'uncertain','replied','interview','offer','rejected','withdrawn')",
            name="application_status_known",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    posting_id: Mapped[int | None] = mapped_column(
        ForeignKey("postings.id", ondelete="SET NULL"), unique=True
    )
    approved_package: Mapped[str | None] = mapped_column(String(64))
    url_hash: Mapped[str] = mapped_column(String(64), unique=True)
    url: Mapped[str] = mapped_column(String(2100))
    company: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[Status] = mapped_column(String(24), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    send_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_inbox_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cv_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="RESTRICT"))
    email_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="RESTRICT"))
    recipient: Mapped[str | None] = mapped_column(String(254))
    recipient_evidence: Mapped[str | None] = mapped_column(String(2100))
    gmail_message_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    gmail_thread_id: Mapped[str | None] = mapped_column(String(200), index=True)


class ApplicationEvent(Base):
    __tablename__ = "application_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[Status] = mapped_column(String(24))
    actor: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ApplicationControl(Base):
    __tablename__ = "application_control"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    auto_authorized: Mapped[bool]
    paused: Mapped[bool]


class DispatchUsage(Base):
    __tablename__ = "dispatch_usage"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer)
