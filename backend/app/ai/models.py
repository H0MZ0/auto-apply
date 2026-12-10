from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AIUsage(Base):
    __tablename__ = "ai_usage"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    provider: Mapped[str] = mapped_column(String(30), primary_key=True)
    requests: Mapped[int]


class AICache(Base):
    __tablename__ = "ai_cache"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    response: Mapped[dict] = mapped_column(JSON)


class AIHealth(Base):
    __tablename__ = "ai_health"

    provider: Mapped[str] = mapped_column(String(30), primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIClaim(Base):
    __tablename__ = "ai_claims"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(String(32))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ListingAnalysis(Base):
    __tablename__ = "listing_analyses"
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id"), primary_key=True)
    source_revision: Mapped[str] = mapped_column(String(64))
    profile_revision: Mapped[int]
    material_version: Mapped[int]
    context_key: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
