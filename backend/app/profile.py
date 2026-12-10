from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import JSON, CheckConstraint, Integer, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db import Base, get_session

router = APIRouter(prefix="/api/profile", tags=["profile"])
Database = Annotated[Session, Depends(get_session)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class CandidateRecord(Base):
    __tablename__ = "candidate_profile"
    __table_args__ = (
        CheckConstraint("id = 1", name="candidate_profile_singleton"),
        CheckConstraint("revision >= 1", name="candidate_profile_revision_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    revision: Mapped[int]
    document: Mapped[dict] = mapped_column(JSON)


class ProfileModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Fact(ProfileModel):
    kind: Literal[
        "name",
        "given_name",
        "family_name",
        "email",
        "phone",
        "github",
        "linkedin",
        "portfolio",
        "language",
        "work_authorization",
        "screening_answer",
        "location",
        "education",
        "availability",
        "skill",
        "project",
        "experience",
    ]
    value: ShortText
    details: str = Field(default="", max_length=1200)
    verified: bool = False


class MatchWeights(ProfileModel):
    role: int = Field(default=25, ge=0, le=100)
    required_skills: int = Field(default=30, ge=0, le=100)
    projects: int = Field(default=20, ge=0, le=100)
    qualifications: int = Field(default=15, ge=0, le=100)
    preferred_skills: int = Field(default=10, ge=0, le=100)

    @model_validator(mode="after")
    def sum_to_hundred(self):
        if sum(self.model_dump().values()) != 100:
            raise ValueError("Match weights must total 100")
        return self


class Preferences(ProfileModel):
    weights: MatchWeights = Field(default_factory=MatchWeights)
    blacklist: list[ShortText] = Field(default_factory=list, max_length=200)
    salary_preference: str = Field(default="", max_length=160)
    paid_only: bool = True
    minimum_months: int = Field(default=4, ge=1, le=24)
    preferred_max_months: int = Field(default=6, ge=1, le=24)
    prefer_remote: bool = True
    onsite_cities: list[ShortText] = Field(
        default_factory=lambda: ["Marrakech", "Benguerir", "Casablanca"], max_length=20
    )
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] = "MA"
    languages: list[Literal["en", "fr"]] = Field(default_factory=lambda: ["en", "fr"], min_length=1)

    @model_validator(mode="after")
    def check_duration(self):
        if self.preferred_max_months < self.minimum_months:
            raise ValueError("Preferred maximum must be at least the minimum duration")
        return self


class Profile(ProfileModel):
    revision: int = Field(default=0, ge=0)
    facts: list[Fact] = Field(default_factory=list, max_length=150)
    preferences: Preferences = Field(default_factory=Preferences)

    @model_validator(mode="after")
    def check_facts(self):
        keys = [
            (
                fact.kind,
                ""
                if fact.kind
                in {"name", "given_name", "family_name", "email", "location", "availability"}
                else fact.value.casefold(),
            )
            for fact in self.facts
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("Each identity field and each fact must be unique")
        return self


def read_profile(session: Session) -> Profile:
    record = session.get(CandidateRecord, 1)
    if record is None:
        return Profile()
    return Profile.model_validate({**record.document, "revision": record.revision})


@router.get("")
def get_profile(session: Database) -> Profile:
    return read_profile(session)


@router.put("")
def save_profile(profile: Profile, session: Database) -> Profile:
    document = profile.model_dump(mode="json", exclude={"revision"})
    revision = profile.revision + 1
    if profile.revision == 0:
        session.add(CandidateRecord(id=1, document=document, revision=revision))
    else:
        changed = session.scalar(
            update(CandidateRecord)
            .where(CandidateRecord.id == 1, CandidateRecord.revision == profile.revision)
            .values(document=document, revision=revision)
            .returning(CandidateRecord.id)
        )
        if changed is None:
            raise HTTPException(409, "Profile changed. Reload and try again.")

    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if profile.revision == 0:
            raise HTTPException(409, "Profile already exists. Reload and try again.") from exc
        raise

    return profile.model_copy(update={"revision": revision})
