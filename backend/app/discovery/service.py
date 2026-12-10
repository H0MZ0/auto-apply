from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic

import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.discovery.ats import ATS_ADAPTERS, invalid_rows, scan_deadline
from app.discovery.eligibility import canonical_url, internship_candidate
from app.discovery.models import CompanySource, Posting
from app.discovery.revisions import material_digest
from app.discovery.schema import Internship, SourceSpec

DISCOVERY_COOLDOWN = timedelta(minutes=30)


def save_postings(session: Session, jobs: list[Internship], *, commit: bool = True) -> list[int]:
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
    if commit:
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
    from app.discovery.evidence import derive_evidence
    from app.discovery.matching import deterministic_match
    from app.profile import read_profile

    marker = scan_deadline.set(monotonic() + 120)
    invalid_marker = invalid_rows.set(0)
    try:
        with httpx.Client(
            timeout=20, trust_env=False, headers={"User-Agent": "InternshipHunter/0.2"}
        ) as client:
            jobs = ATS_ADAPTERS[kind].discover(source, client)
        profile = read_profile(session)
        candidates = [job for job in jobs if internship_candidate(job)]
        qualified = sum(
            deterministic_match(derive_evidence(job), profile, True).status == "eligible"
            for job in candidates
        )
        ids = save_postings(session, jobs, commit=False)
        skipped = invalid_rows.get()
        if not skipped:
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
        session.execute(
            update(CompanySource)
            .where(CompanySource.kind == kind, CompanySource.key == key)
            .values(
                last_success_at=CompanySource.last_success_at if skipped else datetime.now(UTC),
                last_error=f"Skipped {skipped} malformed rows. Earlier postings retained."
                if skipped
                else None,
                failure_streak=CompanySource.failure_streak + 1 if skipped else 0,
                observed_count=len(ids),
                intern_count=len(candidates),
                qualified_count=qualified,
            )
        )
        session.commit()
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
        session.rollback()
        reason = (
            f"Provider HTTP {exc.response.status_code}"
            if isinstance(exc, httpx.HTTPStatusError)
            else type(exc).__name__
        )
        session.execute(
            update(CompanySource)
            .where(CompanySource.kind == kind, CompanySource.key == key)
            .values(
                last_error=f"{reason}. Check board identity, availability and supported response format.",
                failure_streak=CompanySource.failure_streak + 1,
            )
        )
        session.commit()
        raise ValueError("Scan incomplete; previous postings retained.") from exc
    finally:
        scan_deadline.reset(marker)
        invalid_rows.reset(invalid_marker)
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
