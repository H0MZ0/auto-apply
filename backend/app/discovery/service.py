from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.discovery.ats import ATS_ADAPTERS
from app.discovery.models import CompanySource, Posting
from app.discovery.schema import Internship, SourceSpec

DISCOVERY_COOLDOWN = timedelta(minutes=30)


def save_postings(session: Session, jobs: list[Internship]) -> list[int]:
    if not jobs:
        return []
    rows = {
        (job.source.kind, job.source.key, job.external_id): job.model_dump(mode="json")
        for job in jobs
    }
    ids = []
    for start in range(0, len(rows), 200):
        statement = insert(Posting).values(
            [
                dict(source_kind=kind, source_key=key, external_id=external_id, document=document)
                for (kind, key, external_id), document in list(rows.items())[start : start + 200]
            ]
        )
        statement = statement.on_conflict_do_update(
            constraint="posting_source_identity",
            set_={"document": statement.excluded.document, "last_seen_at": datetime.now(UTC)},
        ).returning(Posting.id)
        ids.extend(session.scalars(statement))
    session.commit()
    return ids


def scan_source(session: Session, kind: str, key: str) -> int | None:
    now = datetime.now(UTC)
    company = session.scalar(
        update(CompanySource)
        .where(
            CompanySource.kind == kind,
            CompanySource.key == key,
            CompanySource.enabled.is_(True),
            or_(
                CompanySource.last_attempt_at.is_(None),
                CompanySource.last_attempt_at <= now - DISCOVERY_COOLDOWN,
            ),
        )
        .values(last_attempt_at=now)
        .returning(CompanySource.company)
    )
    session.commit()
    if company is None:
        return None
    source = SourceSpec(kind=kind, key=key, company=company)
    with httpx.Client(timeout=20, headers={"User-Agent": "InternshipHunter/0.1"}) as client:
        jobs = ATS_ADAPTERS[kind].discover(source, client)
    return len(save_postings(session, jobs))


def enabled_sources(session: Session) -> list[tuple[str, str]]:
    return [
        (kind, key)
        for kind, key in session.execute(
            select(CompanySource.kind, CompanySource.key).where(CompanySource.enabled.is_(True))
        )
    ]
