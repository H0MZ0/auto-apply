from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.discovery.revisions import digest, material_digest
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

    material_hash: Mapped[str | None] = mapped_column(String(64))
    material_version: Mapped[int] = mapped_column(server_default="1")

    def revision(self) -> str:
        return digest(
            [
                self.id,
                self.material_version,
                self.material_hash or material_digest(self.internship()),
            ]
        )

    def internship(self) -> Internship:
        return Internship.model_validate(self.document)


class CompanySource(Base):
    __tablename__ = "company_sources"

    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    company: Mapped[str] = mapped_column(String(300))
    enabled: Mapped[bool]
    official_domain: Mapped[str | None] = mapped_column(String(300))
    last_error: Mapped[str | None] = mapped_column(String(300))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_streak: Mapped[int] = mapped_column(server_default="0")
    observed_count: Mapped[int] = mapped_column(server_default="0")
    intern_count: Mapped[int] = mapped_column(server_default="0")
    qualified_count: Mapped[int] = mapped_column(server_default="0")
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PostingReview(Base):
    __tablename__ = "posting_reviews"

    url_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    document: Mapped[dict] = mapped_column(JSON)
    source_revision: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PostingHistory(Base):
    __tablename__ = "posting_history"
    __table_args__ = (UniqueConstraint("posting_id", "version", name="historical_posting_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    posting_id: Mapped[int] = mapped_column(ForeignKey("postings.id"))
    version: Mapped[int]
    document: Mapped[dict] = mapped_column(JSON)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VerificationHistory(Base):
    __tablename__ = "verification_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    url_hash: Mapped[str] = mapped_column(String(64))
    source_revision: Mapped[str | None] = mapped_column(String(64))
    document: Mapped[dict] = mapped_column(JSON)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
