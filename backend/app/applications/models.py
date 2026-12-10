from datetime import date, datetime
from typing import Literal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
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
        Index("ix_applications_queue", "status", "next_attempt_at", "id"),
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
    manual_only: Mapped[bool] = mapped_column(server_default="false")
    prepared_by_worker: Mapped[bool] = mapped_column(server_default="false")
    package_key: Mapped[str | None] = mapped_column(String(64))
    destination_quote: Mapped[str | None] = mapped_column(Text)
    queue_reason: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queue_attempts: Mapped[int] = mapped_column(server_default="0")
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
    preparation_enabled: Mapped[bool] = mapped_column(server_default="false")
    auto_authorized: Mapped[bool]
    paused: Mapped[bool]


class DispatchUsage(Base):
    __tablename__ = "dispatch_usage"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer)


class PreparationResult(Base):
    __tablename__ = "preparation_results"
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id"), primary_key=True)
    material_version: Mapped[int]
    profile_revision: Mapped[int]
    review_stamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    domain: Mapped[str | None] = mapped_column(String(253))
    status: Mapped[str] = mapped_column(String(24))
    detail: Mapped[str] = mapped_column(Text)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id"))


class CompanyDispatchUsage(Base):
    __tablename__ = "company_dispatch_usage"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    company: Mapped[str] = mapped_column(String(300), primary_key=True)
    attempts: Mapped[int]


class VacancyClaim(Base):
    __tablename__ = "vacancy_claims"
    identity: Mapped[str] = mapped_column(String(400), primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"))
