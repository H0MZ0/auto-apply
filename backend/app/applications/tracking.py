from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, StringConstraints
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.applications.models import Application, ApplicationEvent, Status
from app.discovery.eligibility import canonical_url
from app.discovery.matching import find_posting
from app.discovery.schema import Label
from app.profile import Database, ProfileModel

router = APIRouter(prefix="/api/applications", tags=["applications"])
MANUAL_TRANSITIONS = {
    "draft": {"pending_review", "submitted", "withdrawn"},
    "pending_review": {"draft", "submitted", "withdrawn"},
    "approved": {"draft", "submitted", "withdrawn"},
    "dry_run": {"draft", "submitted", "withdrawn"},
    "uncertain": {"submitted", "withdrawn"},
    "submitted": {"replied", "interview", "offer", "rejected", "withdrawn"},
    "replied": {"interview", "offer", "rejected", "withdrawn"},
    "interview": {"offer", "rejected", "withdrawn"},
}


class ApplicationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    posting_id: int | None
    url: str
    company: str
    title: str
    status: Status
    created_at: datetime
    submitted_at: datetime | None
    cv_id: int | None
    email_id: int | None
    recipient: str | None
    recipient_evidence: str | None
    manual_only: bool
    queue_reason: str | None
    destination_quote: str | None
    gmail_thread_id: str | None


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: Status
    actor: str
    detail: str
    created_at: datetime


class StartApplication(ProfileModel):
    posting_id: int = Field(gt=0)


class ChangeStatus(ProfileModel):
    status: Status
    evidence: Annotated[str, StringConstraints(min_length=5, max_length=2500)]


class HistoricalApplication(ProfileModel):
    url: HttpUrl
    company: Label
    title: Label
    status: Literal["submitted", "replied", "interview", "offer", "rejected", "withdrawn"] = (
        "submitted"
    )
    submitted_at: AwareDatetime
    evidence: Annotated[str, StringConstraints(min_length=5, max_length=2500)]


def get_application(session: Session, application_id: int, *, lock: bool = False) -> Application:
    item = session.get(Application, application_id, with_for_update=lock, populate_existing=lock)
    if item is None:
        raise HTTPException(404, "Application not found")
    return item


def append_event(session: Session, item: Application, actor: str, detail: str) -> None:
    session.add(
        ApplicationEvent(application_id=item.id, status=item.status, actor=actor, detail=detail)
    )


def move(session: Session, item: Application, status: Status, actor: str, detail: str) -> None:
    item.status = status
    if status == "submitted" and item.submitted_at is None:
        item.submitted_at = datetime.now(UTC)
    append_event(session, item, actor, detail)


def create_application(
    session: Session, values: dict, actor: str, detail: str
) -> Application | None:
    application_id = session.scalar(
        insert(Application).values(**values).on_conflict_do_nothing().returning(Application.id)
    )
    if application_id is None:
        return None
    item = get_application(session, application_id)
    append_event(session, item, actor, detail)
    return item


@router.get("")
def list_applications(
    session: Database,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    status: Status | None = None,
) -> list[ApplicationView]:
    statement = select(Application).order_by(Application.id.desc()).limit(limit)
    if status is not None:
        statement = statement.where(Application.status == status)
    return [ApplicationView.model_validate(item) for item in session.scalars(statement)]


@router.post("", status_code=201)
def start_application(request: StartApplication, session: Database) -> ApplicationView:
    posting = find_posting(session, request.posting_id)
    job = posting.internship()
    item = create_application(
        session,
        {
            "posting_id": posting.id,
            "url_hash": posting.url_hash,
            "url": str(job.url),
            "title": job.title,
            "company": job.source.company,
            "status": "draft",
        },
        "owner",
        "Application draft created",
    )
    if item is None:
        raise HTTPException(409, "An application for this posting already exists")
    session.commit()
    return ApplicationView.model_validate(item)


@router.post("/import")
def import_history(
    history: Annotated[list[HistoricalApplication], Field(min_length=1, max_length=500)],
    session: Database,
) -> dict[str, int]:
    imported = 0
    for entry in history:
        if entry.url.scheme != "https" or entry.url.username or entry.url.password:
            raise HTTPException(422, "Application URLs must use HTTPS without credentials")
        if entry.submitted_at > datetime.now(UTC):
            raise HTTPException(422, "Historical submission dates cannot be in the future")
        digest = sha256(canonical_url(str(entry.url)).encode()).hexdigest()
        item = create_application(
            session,
            {
                "url_hash": digest,
                "url": str(entry.url),
                "company": entry.company,
                "title": entry.title,
                "status": entry.status,
                "submitted_at": entry.submitted_at,
            },
            "history",
            entry.evidence,
        )
        imported += item is not None
    session.commit()
    return {"imported": imported, "duplicates": len(history) - imported}


@router.get("/{application_id}/events")
def events(application_id: int, session: Database) -> list[EventView]:
    get_application(session, application_id)
    rows = session.scalars(
        select(ApplicationEvent)
        .where(ApplicationEvent.application_id == application_id)
        .order_by(ApplicationEvent.id)
    )
    return [EventView.model_validate(event) for event in rows]


@router.post("/{application_id}/status")
def change_status(application_id: int, value: ChangeStatus, session: Database) -> ApplicationView:
    item = get_application(session, application_id, lock=True)
    if value.status not in MANUAL_TRANSITIONS.get(item.status, ()):
        raise HTTPException(409, "This application state change is unavailable")
    item.package_key = item.approved_package = None
    item.manual_only = True
    move(session, item, value.status, "owner", value.evidence)
    session.commit()
    return ApplicationView.model_validate(item)


@router.get("/{application_id:int}")
def application_detail(application_id: int, session: Database) -> ApplicationView:
    return ApplicationView.model_validate(get_application(session, application_id))


class ManualOnly(ProfileModel):
    enabled: bool


@router.put("/{application_id:int}/manual-only")
def manual_only(application_id: int, value: ManualOnly, session: Database) -> ApplicationView:
    item = get_application(session, application_id, lock=True)
    item.manual_only = value.enabled
    append_event(
        session, item, "owner", "Manual-only flag " + ("enabled" if value.enabled else "disabled")
    )
    session.commit()
    return ApplicationView.model_validate(item)
