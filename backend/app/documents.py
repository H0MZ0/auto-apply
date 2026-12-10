import re
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import EmailStr, Field, TypeAdapter
from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, func, select
from sqlalchemy.orm import Mapped, mapped_column
from weasyprint import HTML

from app.db import Base
from app.discovery.eligibility import fold
from app.discovery.matching import KNOWN_SKILLS, document_profile, find_posting, has_skill
from app.discovery.models import Posting
from app.discovery.schema import Internship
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
    source_revision: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    language: Mapped[str] = mapped_column(String(2))
    content_type: Mapped[str] = mapped_column(String(80))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentVersion(ProfileModel):
    stale: bool = False
    source_revision: str | None = None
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
    contact = []
    for fact in facts:
        if fact.kind == "email":
            contact.append(str(TypeAdapter(EmailStr).validate_python(fact.value)))
        elif fact.kind in {"location", "availability", "phone", "github", "linkedin", "portfolio"}:
            contact.append(fact.value)
    education, experience, projects, skills_label = CV_LABELS[language]
    sections = []
    for kind, label, limit in (
        ("education", education, 2),
        ("experience", experience, 3),
        ("project", projects, 4),
    ):
        entries = [fact for fact in facts if fact.kind == kind]
        skills_in_job = [
            fact.value
            for fact in facts
            if fact.kind == "skill" and has_skill(fold(job_text), fact.value)
        ]
        entries.sort(
            key=lambda fact: sum(
                has_skill(fold(fact.value + " " + fact.details), skill) for skill in skills_in_job
            ),
            reverse=True,
        )
        entries = entries[:limit]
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
    source_revision: str | None,
) -> DocumentVersion:
    record = Document(
        posting_id=request.posting_id,
        profile_revision=revision,
        source_revision=source_revision,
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
    source_revision = None
    job_text = ""
    if request.posting_id:
        posting = find_posting(session, request.posting_id)
        source_revision = posting.revision()
        job = posting.internship()
        profile = document_profile(session, posting, profile)
        job_text = f"{job.title}\n{job.description}"
    try:
        content = generate_cv(profile, request.language, job_text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return store_version(
        session,
        request,
        profile.revision,
        source_revision=source_revision,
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
            Document.source_revision,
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
    rows = [DocumentVersion.model_validate(row) for row in session.execute(statement).mappings()]
    profile_revision = read_profile(session).revision
    ids = {row.posting_id for row in rows if row.posting_id}
    versions = (
        {p.id: p.revision() for p in session.scalars(select(Posting).where(Posting.id.in_(ids)))}
        if ids
        else {}
    )
    for row in rows:
        row.stale = row.kind != "original_cv" and (
            row.profile_revision != profile_revision
            or bool(row.posting_id and versions.get(row.posting_id) != row.source_revision)
        )
    return rows


@router.get("/{document_id}/content")
def get_document(document_id: int, session: Database) -> Response:
    record = session.get(Document, document_id)
    if record is None:
        raise HTTPException(404, "Document not found")
    suffix = "pdf" if record.content_type == "application/pdf" else "json"
    return Response(
        record.content,
        media_type=record.content_type,
        headers={
            **(
                {"Content-Security-Policy": "sandbox; default-src 'none'"}
                if record.kind == "original_cv"
                else {}
            ),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'{("attachment" if record.kind == "original_cv" else "inline")}; filename="{record.kind}-{record.id}.{suffix}"',
        },
    )


class DraftRequest(GenerateDocument):
    posting_id: int = Field(gt=0)
    kind: Literal["email", "cover_letter"] = "email"


class Draft(ProfileModel):
    subject: str = Field(min_length=1, max_length=200, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=10000)


def generate_draft(profile: Profile, job: Internship, language: Language, kind: str) -> Draft:
    verified = [fact for fact in profile.facts if fact.verified]
    name = next((fact.value for fact in verified if fact.kind == "name"), None)
    if not name:
        raise ValueError("A verified candidate name is required")
    description = fold(f"{job.title}\n{job.description}")
    skills = [
        fact.value
        for fact in verified
        if fact.kind == "skill" and has_skill(description, fact.value)
    ][:8]
    projects = [fact for fact in verified if fact.kind == "project"]

    def relevance(fact):
        return int(has_skill(description, fact.value)) + sum(
            has_skill(fold(fact.details), skill) for skill in skills
        )

    project = max(projects, key=relevance, default=None)
    if project and not relevance(project):
        project = None
    title = " ".join(job.title.split())
    company = " ".join(job.source.company.split())
    prefix = "Application" if language == "en" else "Candidature"
    body = templates.get_template(f"application_{language}.txt").render(
        cover=kind == "cover_letter",
        title=title,
        company=company,
        name=name,
        education=next((fact.value for fact in verified if fact.kind == "education"), None),
        availability=next((fact.value for fact in verified if fact.kind == "availability"), None),
        project=project,
        skills=skills,
    )
    return Draft(subject=f"{prefix} - {title}"[:200], body=re.sub(r"\n{3,}", "\n\n", body).strip())


@router.post("/draft", status_code=201)
def create_draft(request: DraftRequest, session: Database) -> DocumentVersion:
    profile = read_profile(session)
    posting = find_posting(session, request.posting_id)
    profile = document_profile(session, posting, profile)
    job = posting.internship()
    try:
        draft = generate_draft(profile, job, request.language, request.kind)
    except ValueError as exc:
        raise HTTPException(422, "Draft requires valid, verified profile facts") from exc
    return store_version(
        session,
        request,
        profile.revision,
        source_revision=posting.revision(),
        kind=request.kind,
        content_type="application/json",
        content=draft.model_dump_json().encode(),
    )


class OriginalCV(ProfileModel):
    pdf_base64: str = Field(min_length=8, max_length=1_333_336)


@router.post("/original", status_code=201)
def import_original(value: OriginalCV, session: Database) -> dict:
    import base64
    import subprocess
    import sys

    try:
        data = base64.b64decode(value.pdf_base64, validate=True)
        if len(data) > 1_000_000 or not data.startswith(b"%PDF-"):
            raise ValueError
        extracted = subprocess.run(
            [sys.executable, "-m", "app.read_cv"],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=7,
            check=True,
            env={"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8"},
        ).stdout.decode("utf-8")
    except (ValueError, subprocess.SubprocessError):
        raise HTTPException(
            422, "Choose a readable, unencrypted PDF of at most eight pages and 1 MB"
        ) from None
    profile = read_profile(session)
    proposed = [
        {"kind": "skill", "value": skill, "details": "", "verified": False}
        for skill in KNOWN_SKILLS
        if has_skill(fold(extracted), skill)
    ]
    for address in dict.fromkeys(re.findall(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", extracted)):
        if not any(f.kind == "email" for f in profile.facts):
            proposed.append({"kind": "email", "value": address, "details": "", "verified": False})
        break
    doc = Document(
        kind="original_cv",
        content_type="application/pdf",
        language=profile.preferences.languages[0],
        content=data,
        profile_revision=profile.revision,
        posting_id=None,
    )
    session.add(doc)
    session.commit()
    return {
        "document_id": doc.id,
        "proposals": [
            v
            for v in proposed
            if not any(
                f.kind == v["kind"] and f.value.casefold() == v["value"].casefold()
                for f in profile.facts
            )
        ],
    }


@router.post("/{document_id:int}/edit", status_code=201)
def edit_draft(document_id: int, value: Draft, session: Database) -> DocumentVersion:
    original = session.get(Document, document_id)
    if not original or original.kind not in {"email", "cover_letter"} or not original.posting_id:
        raise HTTPException(422, "Select an existing email or cover letter")
    if (
        original.profile_revision != read_profile(session).revision
        or original.source_revision != find_posting(session, original.posting_id).revision()
    ):
        raise HTTPException(409, "Regenerate the stale draft before editing it")
    return store_version(
        session,
        GenerateDocument(posting_id=original.posting_id, language=original.language),
        original.profile_revision,
        kind=original.kind,
        content_type="application/json",
        content=value.model_dump_json().encode(),
        source_revision=original.source_revision,
    )
