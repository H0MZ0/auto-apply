from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.discovery.email_import import EmailImport, parse_recruitment_email
from app.discovery.models import CompanySource
from app.discovery.schema import BoardKey, SourceSpec
from app.discovery.service import save_postings, scan_source
from app.profile import Database

router = APIRouter(prefix="/api", tags=["discovery"])
BoardKind = Literal["greenhouse", "lever", "lever_eu"]


class CompanyBoard(SourceSpec):
    kind: BoardKind
    enabled: bool = True


@router.get("/sources")
def get_sources(session: Database) -> list[CompanyBoard]:
    return [
        CompanyBoard(kind=row.kind, key=row.key, company=row.company, enabled=row.enabled)
        for row in session.scalars(select(CompanySource).order_by(CompanySource.company))
    ]


@router.put("/sources")
def save_source(value: CompanyBoard, session: Database) -> CompanyBoard:
    session.execute(
        insert(CompanySource)
        .values(**value.model_dump())
        .on_conflict_do_update(
            index_elements=[CompanySource.kind, CompanySource.key],
            set_={"company": value.company, "enabled": value.enabled},
        )
    )
    session.commit()
    return value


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
