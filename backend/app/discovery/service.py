from datetime import UTC, datetime, timedelta
from hashlib import sha256

import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.discovery.ats import ATS_ADAPTERS
from app.discovery.eligibility import canonical_url, internship_candidate
from app.discovery.models import CompanySource, Posting
from app.discovery.revisions import material_digest
from app.discovery.schema import Internship, SourceSpec

DISCOVERY_COOLDOWN = timedelta(minutes=30)


def save_postings(session: Session, jobs: list[Internship]) -> list[int]:
    if not jobs:
        return []
    rows = {}
    for job in jobs:
        normalized = canonical_url(str(job.url))
        rows[job.source.kind, job.source.key, job.external_id] = {
            "source_kind": job.source.kind,
            "source_key": job.source.key,
            "external_id": job.external_id,
            "document": job.model_dump(mode="json"),
            "canonical_url": normalized,
            "material_hash": material_digest(job),
            "url_hash": sha256(normalized.encode()).hexdigest(),
            "active": True,
            "internship_candidate": internship_candidate(job),
        }
    values = list(rows.values())
    ids = []
    for start in range(0, len(values), 200):
        statement = insert(Posting).values(values[start : start + 200])
        statement = statement.on_conflict_do_update(
            constraint="posting_source_identity",
            set_={
                "document": statement.excluded.document,
                "material_hash": statement.excluded.material_hash,
                "canonical_url": statement.excluded.canonical_url,
                "url_hash": statement.excluded.url_hash,
                "active": True,
                "internship_candidate": statement.excluded.internship_candidate,
                "last_seen_at": datetime.now(UTC),
            },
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
    ids = save_postings(session, jobs)
    session.execute(
        update(Posting)
        .where(
            Posting.source_kind == kind,
            Posting.source_key == key,
            Posting.last_seen_at < now,
            Posting.active.is_(True),
        )
        .values(active=False)
    )
    session.commit()
    return len(ids)


def enabled_sources(session: Session) -> list[tuple[str, str]]:
    return [
        (kind, key)
        for kind, key in session.execute(
            select(CompanySource.kind, CompanySource.key).where(CompanySource.enabled.is_(True))
        )
    ]


def distinct_postings(*, candidates_only: bool = False):
    ranked = select(
        Posting.id,
        func.row_number()
        .over(
            partition_by=Posting.url_hash,
            order_by=(Posting.active.desc(), Posting.id),
        )
        .label("source_rank"),
    )
    if candidates_only:
        ranked = ranked.where(Posting.internship_candidate.is_(True))
    ranked = ranked.subquery()
    return select(Posting).join(ranked, ranked.c.id == Posting.id).where(ranked.c.source_rank == 1)
