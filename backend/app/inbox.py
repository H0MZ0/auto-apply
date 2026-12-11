import base64
import logging
import os
import re
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from app import gmail
from app.applications.delivery import GMAIL_ID
from app.applications.destination import resolve_destination
from app.applications.models import Application
from app.applications.tracking import append_event, create_application, move
from app.db import Base, get_engine
from app.discovery.eligibility import fold
from app.discovery.email_import import EmailImport, parse_recruitment_email
from app.discovery.job_alerts import platform_vacancy
from app.discovery.leads import FeedCursor, record_lead
from app.discovery.models import CompanySource, Posting
from app.discovery.service import save_postings
from app.profile import Database

router = APIRouter(prefix="/api/inbox", tags=["inbox"])
logger = logging.getLogger(__name__)
ReplyKind = Literal[
    "reply",
    "interview",
    "rejection",
    "acknowledgment",
    "bounce",
    "automatic",
    "assessment",
    "offer",
    "information",
    "unclassified",
]


class InboxMessage(Base):
    __tablename__ = "inbox_messages"

    gmail_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"), index=True
    )
    sender: Mapped[str] = mapped_column(String(500))
    subject: Mapped[str] = mapped_column(String(500))
    snippet: Mapped[str] = mapped_column(Text)
    kind: Mapped[ReplyKind] = mapped_column(String(24))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AlertImport(Base):
    __tablename__ = "gmail_alert_imports"

    gmail_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    gmail_id: str
    application_id: int
    sender: str
    subject: str
    snippet: str
    kind: ReplyKind
    received_at: datetime


def classify(subject: str, snippet: str) -> ReplyKind:
    text = fold(f"{subject} {snippet}")
    if re.search(
        r"delivery status notification|undeliverable|delivery failure|mail delivery failed|adresse introuvable",
        text,
    ):
        return "bounce"
    if re.search(
        r"we (?:have )?received your application|application received|candidature (?:bien )?recue|accuse de reception",
        text,
    ):
        return "acknowledgment"
    if re.search(r"out of office|automatic reply|reponse automatique", text):
        return "automatic"
    if re.search(r"coding assessment|technical assessment|test technique", text):
        return "assessment"
    if re.search(
        r"\b(?:not selected|not move forward|regret to inform|candidature non retenue|"
        r"ne pouvons pas donner suite|unable to offer (?:you )?an interview)\b",
        text,
    ):
        return "rejection"
    if re.search(
        r"\b(?:interview invitation|schedule (?:an|your) interview|invite you (?:to|for) (?:an )?interview|"
        r"invitation a un entretien|convocation a un entretien|planifier un entretien)\b",
        text,
    ):
        return "interview"
    if re.search(
        r"offer letter|offer you (?:the|an?) (?:position|internship)|proposition de stage", text
    ):
        return "offer"
    if re.search(
        r"additional information|further information|informations complementaires|pouvez.vous nous (?:envoyer|preciser)",
        text,
    ):
        return "information"
    if not re.search(
        r"application|candidature|internship|recruit|entretien|stage|recrutement", text
    ):
        return "unclassified"
    return "reply"


def collect_replies(session: Session, http: httpx.Client, token: str) -> int:
    applications = session.execute(
        select(Application.id, Application.gmail_thread_id)
        .where(Application.gmail_thread_id.is_not(None))
        .order_by(Application.last_inbox_sync_at.asc().nullsfirst(), Application.id)
        .limit(25)
    ).all()
    session.rollback()
    count = 0
    for app_id, thread_id in applications:
        if not GMAIL_ID.fullmatch(thread_id):
            continue
        thread = gmail.api_get(
            http,
            token,
            f"threads/{thread_id}",
            format="metadata",
            metadataHeaders=["Subject", "From", "Auto-Submitted"],
        )
        if thread.get("id") != thread_id:
            continue
        item = session.get(Application, app_id, with_for_update=True)
        for message in thread.get("messages", []):
            labels = message.get("labelIds", [])
            if any(label in labels for label in ("SENT", "DRAFT", "SPAM", "TRASH")):
                continue
            identifier = message.get("id", "")
            if not GMAIL_ID.fullmatch(identifier):
                continue
            headers = {
                entry["name"].casefold(): entry["value"]
                for entry in message.get("payload", {}).get("headers", [])
            }
            subject = headers.get("subject", "")[:500]
            snippet = message.get("snippet", "")[:2000]
            kind = classify(subject, snippet)
            if (
                kind in {"reply", "unclassified", "offer", "information"}
                and headers.get("auto-submitted", "no").lower() != "no"
            ):
                kind = "automatic"
            inserted = session.scalar(
                insert(InboxMessage)
                .values(
                    gmail_id=identifier,
                    application_id=app_id,
                    sender=headers.get("from", "")[:500],
                    subject=subject,
                    snippet=snippet,
                    kind=kind,
                    received_at=datetime.fromtimestamp(int(message["internalDate"]) / 1000, UTC),
                )
                .on_conflict_do_nothing()
                .returning(InboxMessage.gmail_id)
            )
            if inserted is None:
                continue
            count += 1
            detail = f"Gmail reply {identifier}. Suggested classification: {kind}."
            if item.status == "submitted" and kind in {
                "reply",
                "interview",
                "assessment",
                "information",
                "rejection",
                "offer",
            }:
                move(session, item, "replied", "gmail", detail)
            else:
                append_event(session, item, "gmail", detail)
        item.last_inbox_sync_at = datetime.now(UTC)
        session.commit()
    return count


def alert_listings(
    raw: bytes,
    unsupported: list[str] | None = None,
    vacancies: dict[str, tuple[str, str]] | None = None,
) -> list[EmailImport]:
    if len(raw) > 400_000:
        return []
    message = BytesParser(policy=policy.default).parsebytes(raw)
    body = message.get_body(preferencelist=("html", "plain"))
    if body is None:
        return []
    content = body.get_content()
    if not isinstance(content, str):
        return []
    if body.get_content_subtype() == "html":
        anchors = BeautifulSoup(content, "html.parser").find_all("a", href=True)
        links = [(anchor["href"], anchor.get_text(" ", strip=True)) for anchor in anchors]
    else:
        links = [(url.rstrip(".,)>"), "") for url in re.findall(r'https://[^\s<>"\']+', content)]
    if len(links) > 100 and unsupported is not None:
        unsupported.append("Additional links require review")
    output = {}
    original_subject = str(message.get("Subject", ""))
    for url, label in links[:100]:
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        if vacancies is not None and (vacancy := platform_vacancy(url)):
            platform, link = vacancy
            vacancies[link] = (platform, " ".join(label.split())[:300] or f"{platform} listing")
            continue
        path = parts.path.strip("/").split("/")
        if parts.scheme != "https" or parts.username or parts.password:
            continue
        greenhouse = (
            parts.hostname
            in {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}
            and len(path) == 3
            and path[1] == "jobs"
            and path[2].isdigit()
        )
        lever = parts.hostname in {"jobs.lever.co", "jobs.eu.lever.co"} and len(path) == 2
        ashby = parts.hostname == "jobs.ashbyhq.com" and len(path) == 2
        smart = (
            parts.hostname == "jobs.smartrecruiters.com"
            and len(path) == 2
            and path[1][:1].isdigit()
        )
        if not (greenhouse or lever or ashby or smart) or not re.fullmatch(
            r"[\w.-]{1,100}", path[0]
        ):
            if unsupported is not None:
                unsupported.append("Unrecognized alert link")
            continue
        subject = (
            label
            if label and len(label) < 300 and "\n" not in label and "\r" not in label
            else original_subject
        )
        # Alert digests frequently mix unrelated salaries, locations and instructions. Retain only this link's evidence.
        single = EmailMessage()
        single["Subject"] = subject
        for name in ("From", "Message-ID"):
            if message.get(name):
                single[name] = str(message[name])
        single.set_content(f"{subject}\n{url}\nVerify the details on the employer's listing.")
        output[url] = EmailImport(
            original=single.as_string(),
            url=url,
            company=path[0].replace("-", " "),
        )
    return list(output.values())


ALERT_LABEL = re.compile(r"Label_[0-9]{1,80}")


def selected_alert_label(session: Session) -> str:
    connection = session.get(gmail.GmailConnection, "gmail")
    label = connection.alert_label_id if connection else None
    if label is None:
        label = os.getenv("GMAIL_ALERT_LABEL_ID", "")
    return label if ALERT_LABEL.fullmatch(label) else ""


def gmail_labels(session: Session) -> list[dict[str, str]]:
    try:
        token = gmail.access_token(session)
        with gmail.client() as http:
            payload = gmail.api_get(http, token, "labels")
        return [
            {"id": label["id"], "name": label["name"]}
            for label in payload.get("labels", [])
            if label.get("type") == "user" and ALERT_LABEL.fullmatch(label.get("id", ""))
        ]
    except (gmail.GmailUnavailable, httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(503, "Unable to read labels from the connected Gmail account.") from exc


@router.get("/alert-labels")
def alert_labels(session: Database) -> dict:
    return {"labels": gmail_labels(session), "selected": selected_alert_label(session)}


class AlertLabelSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label_id: str


@router.put("/alert-labels")
def set_alert_label(value: AlertLabelSelection, session: Database) -> dict:
    if value.label_id and (
        not ALERT_LABEL.fullmatch(value.label_id)
        or value.label_id not in {label["id"] for label in gmail_labels(session)}
    ):
        raise HTTPException(422, "Choose an existing Gmail label.")
    connection = session.get(gmail.GmailConnection, "gmail", with_for_update=True)
    if connection is None:
        raise HTTPException(409, "Connect Gmail first.")
    connection.alert_label_id = value.label_id
    session.commit()
    return {"selected": value.label_id}


def collect_alerts(session: Session, http: httpx.Client, token: str) -> int:
    label = selected_alert_label(session)
    if not label:
        return 0
    count = 0
    cursor_key = "gmail:" + label
    saved = session.get(FeedCursor, cursor_key)
    page = saved.cursor if saved else None
    for _ in range(3):
        params = {"labelIds": label, "maxResults": 25, "q": "newer_than:14d"}
        if page:
            params["pageToken"] = page
        batch = gmail.api_get(http, token, "messages", **params)
        for entry in batch.get("messages", []):
            identifier = entry.get("id", "")
            if not GMAIL_ID.fullmatch(identifier) or session.get(AlertImport, identifier):
                continue
            mail = gmail.api_get(http, token, f"messages/{identifier}", format="raw")
            encoded = mail.get("raw", "")
            unsupported: list[str] = []
            vacancies: dict[str, tuple[str, str]] = {}
            listings = (
                alert_listings(
                    base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)),
                    unsupported,
                    vacancies,
                )
                if len(encoded) <= 560_000
                else []
            )
            for url, (platform, title) in vacancies.items():
                record_lead(
                    session,
                    platform,
                    url,
                    title,
                    "Job alert. Verify the employer, location, compensation and duration on the listing.",
                )
                count += 1
            if not (listings or vacancies):
                record_lead(
                    session,
                    "Gmail alert",
                    "https://mail.google.com/mail/u/0/#all/" + identifier,
                    "Review unsupported recruitment announcement",
                    "Open the original alert and import the employer listing manually.",
                )
            incomplete = False
            for listing in listings:
                try:
                    job = parse_recruitment_email(listing)
                except (ValueError, LookupError):
                    incomplete = True
                    continue
                record_lead(
                    session,
                    "Recruitment alert",
                    str(job.url),
                    job.title,
                    "Review the official employer board before enabling ongoing discovery.",
                )
                save_postings(session, [job])
                count += 1
            if (incomplete or (unsupported and not vacancies)) and listings:
                record_lead(
                    session,
                    "Gmail alert",
                    "https://mail.google.com/mail/u/0/#all/" + identifier,
                    "Review remaining links in a recruitment alert",
                    "Open the original alert to review unsupported links.",
                )
            session.execute(
                insert(AlertImport)
                .values(
                    gmail_id=identifier,
                    observed_at=datetime.now(UTC),
                )
                .on_conflict_do_nothing()
            )
            session.commit()
        page = batch.get("nextPageToken")
        session.merge(FeedCursor(key=cursor_key, cursor=page or "", checked_at=datetime.now(UTC)))
        session.commit()
        if not page:
            break
    return count


class SentHistory(BaseModel):
    posting_id: int
    message_id: str


@router.post("/import-sent")
def import_sent(value: SentHistory, session: Database) -> dict:
    """Read only the specified Sent message; persist a historical claim on exact correlation."""
    if not GMAIL_ID.fullmatch(value.message_id):
        raise HTTPException(422, "Invalid Gmail message identifier")
    try:
        token = gmail.access_token(session)
        with gmail.client() as http:
            copy = gmail.api_get(
                http,
                token,
                f"messages/{value.message_id}",
                format="metadata",
                metadataHeaders=["To", "From", "Subject", "Cc", "Bcc"],
            )
        sender = gmail.GmailConfig.load().owner_email.casefold()
    except (gmail.GmailUnavailable, httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Cannot read that message from the authorized mailbox") from exc
    posting = session.get(Posting, value.posting_id, with_for_update=True)
    if not posting:
        raise HTTPException(404, "Listing not found")
    job = posting.internship()
    board = session.get(CompanySource, (job.source.kind, job.source.key))
    recipient, _ = resolve_destination(job.description, board.official_domain if board else None)
    try:
        headers = {h["name"].casefold(): h["value"] for h in copy["payload"]["headers"]}
        subject = fold(headers["subject"])
        recipients = [a.casefold() for _, a in getaddresses([headers["to"]])]
        senders = [a.casefold() for _, a in getaddresses([headers["from"]])]
        timestamp = datetime.fromtimestamp(int(copy["internalDate"]) / 1000, UTC)
        correlated = (
            copy["id"] == value.message_id
            and "SENT" in copy["labelIds"]
            and GMAIL_ID.fullmatch(copy["threadId"])
            and not headers.get("cc")
            and not headers.get("bcc")
            and senders == [sender]
            and recipient
            and recipients == [recipient.casefold()]
            and re.fullmatch(
                r"(?:application|candidature)\s*[-:–]\s*" + re.escape(fold(job.title)), subject
            )
            and timestamp <= datetime.now(UTC)
        )
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        correlated = False
    if not correlated:
        raise HTTPException(
            422,
            "Sent evidence does not establish this employer, role, owner and published recipient. Review and import history manually.",
        )
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(copy["threadId"]))))
    if session.scalar(
        select(Application.id).where(Application.gmail_thread_id == copy["threadId"]).limit(1)
    ):
        raise HTTPException(409, "Gmail thread is already associated with an application")
    item = create_application(
        session,
        dict(
            posting_id=posting.id,
            url_hash=posting.url_hash,
            url=str(job.url),
            company=job.source.company,
            title=job.title,
            status="submitted",
            submitted_at=timestamp,
            manual_only=True,
            gmail_message_id=value.message_id,
            gmail_thread_id=copy["threadId"],
            recipient=recipient,
            recipient_evidence=str(job.url),
        ),
        "owner",
        "Imported matching Gmail Sent metadata. Recipient delivery unknown.",
    )
    if not item:
        raise HTTPException(409, "This vacancy is already tracked")
    session.commit()
    return {"application_id": item.id}


@router.get("")
def inbox(session: Database, limit: Annotated[int, Query(ge=1, le=100)] = 40) -> list[MessageView]:
    rows = session.scalars(
        select(InboxMessage).order_by(InboxMessage.received_at.desc()).limit(limit)
    )
    return [MessageView.model_validate(row) for row in rows]


@router.post("/sync")
def sync(session: Database) -> dict[str, int]:
    try:
        token = gmail.access_token(session)
        with gmail.client() as http:
            return {
                "replies": collect_replies(session, http, token),
                "alerts": collect_alerts(session, http, token),
            }
    except (gmail.GmailUnavailable, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            503, "Gmail sync could not complete. Check the Gmail connection."
        ) from exc


def scheduled_sync() -> dict:
    with Session(get_engine()) as session:
        if session.get(gmail.GmailConnection, "gmail") is None:
            return {"skipped": 1, "note": "Gmail not connected"}
        try:
            result = sync(session)
        except HTTPException:
            session.rollback()
            from app.operations import record

            record(
                session,
                "gmail",
                "Gmail sync unavailable. Check owner authorization and connection health.",
                level="error",
            )
            session.commit()
            raise RuntimeError("Gmail sync unavailable") from None
        else:
            logger.info(
                "Gmail sync recorded %d replies and %d alerts", result["replies"], result["alerts"]
            )
            return result
