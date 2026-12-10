from email import policy
from email.message import EmailMessage
from email.parser import Parser
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.discovery.ats import html_text
from app.discovery.schema import Internship, Label, SourceSpec


class EmailImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    original: str = Field(min_length=1, max_length=400_000)
    company: Label
    url: HttpUrl


def parse_recruitment_email(value: EmailImport) -> Internship:
    message: EmailMessage = Parser(policy=policy.default).parsestr(value.original)
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        raise ValueError("Email must include a text or HTML body")
    description = body.get_content().strip()
    if body.get_content_subtype() == "html":
        description = html_text(description)
    if not description:
        raise ValueError("Email body is empty")
    identifier = str(message.get("Message-ID") or "").strip() or value.original
    return Internship(
        source=SourceSpec(kind="gmail", key="import", company=value.company),
        external_id=sha256(f"{identifier}\n{value.url}".encode()).hexdigest(),
        url=value.url,
        title=str(message.get("Subject") or "").strip(),
        description=description[:40_000],
        evidence={
            "email_from": str(message.get("From") or "")[:1500],
            "origin": "Owner email import",
        },
    )
