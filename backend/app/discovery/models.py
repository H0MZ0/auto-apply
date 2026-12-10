from datetime import datetime

from sqlalchemy import JSON, DateTime, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.discovery.schema import Internship


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (
        UniqueConstraint(
            "source_kind", "source_key", "external_id", name="posting_source_identity"
        ),
        Index("ix_postings_active_candidate", "active", "internship_candidate", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_kind: Mapped[str] = mapped_column(String(24))
    source_key: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(250))
    canonical_url: Mapped[str] = mapped_column(String(2100))
    url_hash: Mapped[str] = mapped_column(String(64), index=True)
    active: Mapped[bool]
    internship_candidate: Mapped[bool] = mapped_column(default=True)
    document: Mapped[dict] = mapped_column(JSON)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    def internship(self) -> Internship:
        return Internship.model_validate(self.document)


class CompanySource(Base):
    __tablename__ = "company_sources"

    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    company: Mapped[str] = mapped_column(String(300))
    enabled: Mapped[bool]
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PostingReview(Base):
    __tablename__ = "posting_reviews"

    url_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    document: Mapped[dict] = mapped_column(JSON)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
