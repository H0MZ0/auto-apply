from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import Field
from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, func, select
from sqlalchemy.orm import Mapped, mapped_column
from weasyprint import HTML

from app.db import Base
from app.discovery.eligibility import fold
from app.discovery.matching import find_posting, has_skill
from app.profile import Database, Profile, ProfileModel, read_profile

router = APIRouter(prefix="/api/documents", tags=["documents"])
Language = Literal["en", "fr"]
templates = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(("html", "xml")),
)
CV_LABELS = {
    "en": ("Education", "Experience", "Projects", "Technical skills"),
    "fr": ("Formation", "Expérience", "Projets", "Compétences techniques"),
}


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    posting_id: Mapped[int | None] = mapped_column(
        ForeignKey("postings.id", ondelete="SET NULL"), index=True
    )
    profile_revision: Mapped[int]
    kind: Mapped[str] = mapped_column(String(24))
    language: Mapped[str] = mapped_column(String(2))
    content_type: Mapped[str] = mapped_column(String(80))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentVersion(ProfileModel):
    id: int
    posting_id: int | None
    profile_revision: int
    kind: str
    language: Language
    content_type: str
    created_at: datetime
    model_config = {"from_attributes": True}


class GenerateDocument(ProfileModel):
    language: Language = "en"
    posting_id: int | None = Field(default=None, gt=0)


def reject_asset(url, *_args, **_kwargs):
    raise ValueError("External assets are disabled")


def generate_cv(profile: Profile, language: Language, job_text: str = "") -> bytes:
    facts = [fact for fact in profile.facts if fact.verified]
    name = next((fact.value for fact in facts if fact.kind == "name"), None)
    if name is None:
        raise ValueError("A verified candidate name is required")
    contact = [fact.value for fact in facts if fact.kind in {"location", "availability"}]
    education, experience, projects, skills_label = CV_LABELS[language]
    sections = []
    for kind, label, limit in (
        ("education", education, 2),
        ("experience", experience, 3),
        ("project", projects, 4),
    ):
        entries = [fact for fact in facts if fact.kind == kind][:limit]
        sections.append(
            (
                label,
                [
                    {
                        "value": fact.value,
                        "details": fact.details[:240].rsplit(" ", 1)[0] + "…"
                        if len(fact.details) > 240
                        else fact.details,
                    }
                    for fact in entries
                ],
            )
        )
    keywords = fold(job_text)
    skills = [fact.value for fact in facts if fact.kind == "skill"]
    skills.sort(key=lambda skill: (not has_skill(keywords, skill), skill.casefold()))
    template = templates.get_template("cv.html")
    while True:
        html = template.render(
            language=language,
            name=name,
            contact=contact,
            sections=sections,
            skills_label=skills_label,
            skills=skills[:24],
        )
        document = HTML(string=html, url_fetcher=reject_asset).render()
        if len(document.pages) == 1:
            return document.write_pdf()
        for _, entries in reversed(sections):
            if entries:
                entries.pop()
                break
        else:
            raise ValueError("Verified contact details exceed one page")


def store_version(
    session: Database,
    request: GenerateDocument,
    revision: int,
    *,
    kind: str,
    content_type: str,
    content: bytes,
) -> DocumentVersion:
    record = Document(
        posting_id=request.posting_id,
        profile_revision=revision,
        language=request.language,
        kind=kind,
        content_type=content_type,
        content=content,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return DocumentVersion.model_validate(record)


@router.post("/cv", status_code=201)
def create_cv(request: GenerateDocument, session: Database) -> DocumentVersion:
    profile = read_profile(session)
    job_text = ""
    if request.posting_id:
        job = find_posting(session, request.posting_id).internship()
        job_text = f"{job.title}\n{job.description}"
    try:
        content = generate_cv(profile, request.language, job_text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return store_version(
        session,
        request,
        profile.revision,
        kind="cv",
        content_type="application/pdf",
        content=content,
    )


@router.get("")
def list_documents(
    session: Database,
    posting_id: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[DocumentVersion]:
    statement = (
        select(
            Document.id,
            Document.posting_id,
            Document.profile_revision,
            Document.kind,
            Document.language,
            Document.content_type,
            Document.created_at,
        )
        .order_by(Document.id.desc())
        .limit(limit)
    )
    if posting_id:
        statement = statement.where(Document.posting_id == posting_id)
    return [DocumentVersion.model_validate(row) for row in session.execute(statement).mappings()]


@router.get("/{document_id}/content")
def get_document(document_id: int, session: Database) -> Response:
    record = session.get(Document, document_id)
    if record is None:
        raise HTTPException(404, "Document not found")
    suffix = "pdf" if record.content_type == "application/pdf" else "txt"
    return Response(
        record.content,
        media_type=record.content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="{record.kind}-{record.id}.{suffix}"',
        },
    )
