from typing import Annotated, Literal, Protocol

import httpx
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
)

BoardKind = Literal[
    "greenhouse", "lever", "lever_eu", "smartrecruiters", "smartrecruiters_ma", "ashby"
]
SourceKind = Literal[BoardKind, "gmail", "manual"]
BoardKey = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
SourceIdentity = Annotated[str, StringConstraints(min_length=1, max_length=250)]


class SourceSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: SourceKind
    key: BoardKey
    company: Label


class Internship(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source: SourceSpec
    external_id: SourceIdentity
    url: HttpUrl
    title: Label
    description: str = Field(max_length=40_000)
    location: Label | None = None
    workplace: Literal["remote", "hybrid", "onsite"] | None = None
    eligible_countries: list[Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]] | None = (
        Field(default=None, max_length=250)
    )
    paid: bool | None = None
    duration_months: int | None = Field(default=None, ge=1, le=36)
    duration_min: int | None = Field(default=None, ge=1, le=36)
    duration_max: int | None = Field(default=None, ge=1, le=36)
    duration_kind: Literal[
        "unknown", "exact", "range", "minimum", "maximum", "flexible", "conflict"
    ] = "unknown"
    compensation: Literal["unknown", "paid", "unpaid", "conditional", "conflict"] = "unknown"
    compensation_amount: str | None = Field(default=None, max_length=32)
    compensation_currency: str | None = Field(default=None, max_length=8)
    worldwide: bool = False
    published_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    evidence: dict[Label, Annotated[str, StringConstraints(max_length=1500)]] = Field(
        default_factory=dict, max_length=20
    )

    @field_validator("url")
    @classmethod
    def check_url(cls, url: HttpUrl) -> HttpUrl:
        if url.scheme != "https" or url.username is not None or url.password is not None:
            raise ValueError("Source URLs must use HTTPS without embedded credentials")
        return url


class SourceAdapter(Protocol):
    def discover(self, source: SourceSpec, client: httpx.Client) -> list[Internship]:
        """Fetch and normalize one authorized source, raising on feed-level errors."""
        ...
