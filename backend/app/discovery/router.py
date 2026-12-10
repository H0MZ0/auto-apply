from datetime import UTC, datetime
from hashlib import sha256
from time import monotonic
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import Field, HttpUrl
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.discovery.ats import ATS_ADAPTERS, invalid_rows, scan_deadline
from app.discovery.email_import import EmailImport, parse_recruitment_email
from app.discovery.models import CompanySource, Posting
from app.discovery.schema import BoardKey, BoardKind, Internship, Label, SourceSpec
from app.discovery.service import DISCOVERY_COOLDOWN, save_postings, scan_source
from app.profile import Database, ProfileModel

router = APIRouter(prefix="/api", tags=["discovery"])


class CompanyBoard(SourceSpec):
    kind: BoardKind
    enabled: bool = True
    official_domain: str | None = Field(
        default=None, max_length=253, pattern=r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$"
    )


class BoardHealth(CompanyBoard):
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    failure_streak: int
    observed_count: int
    intern_count: int
    qualified_count: int
    last_error: str | None


@router.get("/sources")
def get_sources(session: Database) -> list[BoardHealth]:
    return [
        BoardHealth.model_validate(row, from_attributes=True)
        for row in session.scalars(select(CompanySource).order_by(CompanySource.company))
    ]


@router.put("/sources")
def save_source(value: CompanyBoard, session: Database) -> CompanyBoard:
    session.execute(
        insert(CompanySource)
        .values(**value.model_dump())
        .on_conflict_do_update(
            index_elements=[CompanySource.kind, CompanySource.key],
            set_=value.model_dump(exclude={"kind", "key"}, exclude_unset=True),
        )
    )
    session.commit()
    return value


@router.delete("/sources/{kind}/{key}")
def remove_unused_source(kind: BoardKind, key: BoardKey, session: Database) -> dict:
    source = session.get(CompanySource, (kind, key), with_for_update=True)
    if not source:
        raise HTTPException(404, "Board not found")
    if (
        source.enabled
        or source.last_attempt_at is not None
        or session.scalar(
            select(Posting.id)
            .where(Posting.source_kind == kind, Posting.source_key == key)
            .limit(1)
        )
        is not None
    ):
        raise HTTPException(
            409,
            "Only unused disabled boards can be removed. Disable a board to retain its scan history.",
        )
    session.delete(source)
    session.commit()
    return {"removed": True}


@router.post("/sources/import")
def import_registry(
    values: Annotated[list[CompanyBoard], Field(min_length=1, max_length=200)], session: Database
) -> dict:
    # Existing approvals and verified domains are owned by the operator. Imports are proposals.
    inserted = 0
    for value in values:
        added = session.scalar(
            insert(CompanySource)
            .values(
                **{
                    **value.model_dump(),
                    "enabled": False,
                    "official_domain": None,
                }
            )
            .on_conflict_do_nothing()
            .returning(CompanySource.key)
        )
        inserted += added is not None
    session.commit()
    return {"added": inserted}


@router.post("/sources/{kind}/{key}/preview")
def preview_board(kind: BoardKind, key: BoardKey, session: Database) -> dict:
    now = datetime.now(UTC)
    company = session.scalar(
        update(CompanySource)
        .where(
            CompanySource.kind == kind,
            CompanySource.key == key,
            ~CompanySource.enabled,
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
        raise HTTPException(
            409, "Preview requires a saved disabled board outside its scan cooldown"
        )
    marker = scan_deadline.set(monotonic() + 120)
    skipped = invalid_rows.set(0)
    try:
        with httpx.Client(timeout=20, trust_env=False) as client:
            items = ATS_ADAPTERS[kind].discover(
                SourceSpec(kind=kind, key=key, company=company), client
            )
        return {
            "found": len(items),
            "skipped": invalid_rows.get(),
            "items": [{"title": i.title, "url": str(i.url)} for i in items[:8]],
        }
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise HTTPException(
            502, "Preview failed. Check the official board identifier and provider availability."
        ) from exc
    finally:
        invalid_rows.reset(skipped)
        scan_deadline.reset(marker)


@router.post("/sources/{kind}/{key}/scan")
def scan_board(kind: BoardKind, key: BoardKey, session: Database) -> dict[str, int]:
    if session.get(CompanySource, (kind, key)) is None:
        raise HTTPException(404, "Board not configured")
    try:
        count = scan_source(session, kind, key)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "Board could not be read") from exc
    if count is None:
        raise HTTPException(429, "Board is disabled or scanned recently")
    return {"observed": count}


@router.post("/recruitment-import")
def import_recruitment_email(value: EmailImport, session: Database) -> dict[str, int]:
    try:
        internship = parse_recruitment_email(value)
    except (ValueError, LookupError) as exc:
        raise HTTPException(422, "Email or source URL is invalid") from exc
    (posting_id,) = save_postings(session, [internship])
    return {"posting_id": posting_id}


class Announcement(ProfileModel):
    company: Label
    title: Label
    url: HttpUrl
    description: str = Field(min_length=10, max_length=40_000)


@router.post("/announcements")
def import_announcement(value: Announcement, session: Database) -> dict:
    if value.url.scheme != "https" or value.url.username or value.url.password:
        raise HTTPException(422, "Use a public HTTPS employer URL without credentials")
    job = Internship(
        source=SourceSpec(kind="manual", key="announcement", company=value.company),
        external_id=sha256(str(value.url).encode()).hexdigest(),
        title=value.title,
        url=value.url,
        description=value.description,
        evidence={"origin": "Owner-imported announcement"},
    )
    (posting_id,) = save_postings(session, [job])
    return {"posting_id": posting_id}
