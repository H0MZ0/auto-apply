import base64
import logging
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import getaddresses
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import gmail
from app.applications.destination import resolve_destination
from app.applications.models import (
    Application,
    ApplicationControl,
    CompanyDispatchUsage,
    DispatchUsage,
    PreparationResult,
)
from app.applications.readiness import current_listing
from app.applications.submission import (
    application_materials,
    build_message,
    message_reference,
    package_digest,
)
from app.applications.tracking import ApplicationView, get_application, move, router
from app.db import get_engine
from app.discovery.models import CompanySource
from app.operations import record
from app.profile import Database, ProfileModel

logger = logging.getLogger(__name__)
GMAIL_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")


@dataclass(frozen=True)
class DeliveryPolicy:
    dry_run: bool
    auto_enabled: bool
    minimum_score: int
    daily_limit: int

    @classmethod
    def load(cls) -> "DeliveryPolicy":
        try:
            score = max(90, min(100, int(os.getenv("AUTO_APPLY_MIN_SCORE", "90"))))
            limit = max(0, min(100, int(os.getenv("AUTO_APPLY_DAILY_LIMIT", "10"))))
        except ValueError:
            return cls(True, False, 100, 0)
        return cls(
            os.getenv("DRY_RUN", "true").strip().lower() != "false",
            os.getenv("AUTO_APPLY_ENABLED", "false").strip().lower() == "true",
            score,
            limit,
        )


class Automation(ProfileModel):
    dry_run: bool
    automatic_enabled: bool
    preparation_enabled: bool
    owner_authorized: bool
    paused: bool
    minimum_score: int
    daily_limit: int
    company_limit: int
    mode: str


class AuthorizeAutomation(ProfileModel):
    enabled: bool
    confirmation: str = ""


def control(session: Session, *, lock: bool = False) -> ApplicationControl:
    flags = session.get(ApplicationControl, 1, with_for_update=lock, populate_existing=lock)
    if flags is None:
        raise HTTPException(503, "Application controls are unavailable")
    return flags


def automation_state(session: Session) -> Automation:
    flags = control(session)
    policy = DeliveryPolicy.load()
    return Automation(
        dry_run=policy.dry_run,
        automatic_enabled=policy.auto_enabled,
        preparation_enabled=flags.preparation_enabled,
        owner_authorized=flags.auto_authorized,
        paused=flags.paused,
        minimum_score=policy.minimum_score,
        daily_limit=policy.daily_limit,
        company_limit=company_daily_limit(),
        mode="manual dry-run"
        if policy.dry_run
        else "autonomous"
        if policy.auto_enabled and flags.auto_authorized
        else "owner approval",
    )


@router.get("/automation")
def automation(session: Database) -> Automation:
    return automation_state(session)


def require_owner(request: Request) -> None:
    if getattr(request.state, "owner_authenticated", False) is not True:
        raise HTTPException(403, "An authenticated owner session is required for live delivery")


@router.put("/automation")
def authorize_automation(
    value: AuthorizeAutomation, request: Request, session: Database
) -> Automation:
    require_owner(request)
    policy = DeliveryPolicy.load()
    if value.enabled and (
        value.confirmation != "ENABLE AUTONOMOUS APPLICATIONS"
        or policy.dry_run
        or not policy.auto_enabled
        or not policy.daily_limit
    ):
        raise HTTPException(422, "Set live automation explicitly and confirm activation")
    flags = control(session, lock=True)
    flags.auto_authorized = value.enabled
    record(
        session,
        "automation",
        "Owner authorized autonomous delivery"
        if value.enabled
        else "Owner disabled autonomous delivery",
    )
    session.commit()
    return automation_state(session)


class PreparationSetting(ProfileModel):
    enabled: bool


@router.put("/automation/preparation")
def set_preparation(value: PreparationSetting, session: Database) -> Automation:
    flags = control(session, lock=True)
    flags.preparation_enabled = value.enabled
    record(
        session,
        "automation",
        "Owner "
        + ("enabled" if value.enabled else "disabled")
        + " background package preparation.",
    )
    session.commit()
    return automation_state(session)


def company_daily_limit() -> int:
    try:
        return max(0, min(100, int(os.getenv("AUTO_APPLY_COMPANY_LIMIT", "2"))))
    except ValueError:
        return 0


def reserve_dispatch(session: Session, limit: int, company: str) -> bool:
    if limit <= 0:
        return False
    today = datetime.now(ZoneInfo("Africa/Casablanca")).date()
    company_limit = company_daily_limit()
    normalized = " ".join(company.casefold().split())
    if (
        company_limit <= 0
        or session.scalar(
            insert(CompanyDispatchUsage)
            .values(day=today, company=normalized, attempts=1)
            .on_conflict_do_update(
                index_elements=[CompanyDispatchUsage.day, CompanyDispatchUsage.company],
                set_={"attempts": CompanyDispatchUsage.attempts + 1},
                where=CompanyDispatchUsage.attempts < company_limit,
            )
            .returning(CompanyDispatchUsage.attempts)
        )
        is None
    ):
        raise HTTPException(409, "Company daily application limit reached")
    statement = insert(DispatchUsage).values(day=today, attempts=1)
    return (
        session.scalar(
            statement.on_conflict_do_update(
                index_elements=[DispatchUsage.day],
                set_={"attempts": DispatchUsage.attempts + 1},
                where=DispatchUsage.attempts < limit,
            ).returning(DispatchUsage.attempts)
        )
        is not None
    )


def check_gates(policy: DeliveryPolicy, flags: ApplicationControl, *, automatic: bool) -> None:
    if policy.dry_run or flags.paused or not policy.daily_limit:
        raise HTTPException(403, "Live delivery is disabled or paused")
    if automatic and not (policy.auto_enabled and flags.auto_authorized):
        raise HTTPException(403, "Autonomous delivery has not been activated")


def send_and_verify(
    http: httpx.Client, token: str, message: EmailMessage, *, thread: str | None = None
) -> tuple[str, str]:
    payload = base64.urlsafe_b64encode(message.as_bytes()).decode()
    sent = http.post(
        f"{gmail.GMAIL_API}/messages/send",
        json={"raw": payload, **({"threadId": thread} if thread else {})},
        headers={"Authorization": f"Bearer {token}"},
    )
    sent.raise_for_status()
    result = sent.json()
    message_id, thread_id = result.get("id"), result.get("threadId")
    if thread and thread_id != thread:
        raise gmail.GmailUnavailable("Sent copy belongs to a different thread")
    return verify_sent_copy(
        http,
        token,
        message_id,
        thread_id,
        str(message["Message-ID"]),
        message["To"].addresses[0].addr_spec,
    )


def verify_sent_copy(http, token, message_id, thread_id, reference, recipient):
    if not all(
        isinstance(value, str) and GMAIL_ID.fullmatch(value) for value in (message_id, thread_id)
    ):
        raise gmail.GmailUnavailable("Gmail returned invalid delivery identifiers")
    copy = gmail.api_get(
        http,
        token,
        f"messages/{message_id}",
        format="metadata",
        metadataHeaders=["Message-ID", "To"],
    )
    headers = {header["name"].casefold(): header["value"] for header in copy["payload"]["headers"]}
    recipients = getaddresses([headers.get("to", "")])
    if (
        copy.get("id") != message_id
        or copy.get("threadId") != thread_id
        or "SENT" not in copy.get("labelIds", [])
        or headers.get("message-id") != reference
        or len(recipients) != 1
        or recipients[0][1].casefold() != recipient.casefold()
    ):
        raise gmail.GmailUnavailable("Gmail Sent copy did not match the recorded application")
    return message_id, thread_id


def dispatch(session: Session, application_id: int, *, automatic: bool) -> ApplicationView:
    policy = DeliveryPolicy.load()
    check_gates(policy, control(session), automatic=automatic)
    statuses = {"draft", "approved"} if automatic else {"approved"}
    preliminary = get_application(session, application_id)
    if preliminary.status not in statuses:
        raise HTTPException(409, "This application is not approved or has already been attempted")
    if automatic and preliminary.manual_only:
        raise HTTPException(422, "This application is manual-only")
    current_listing(session, preliminary.posting_id, lock=False)
    session.rollback()
    try:
        sender = gmail.GmailConfig.load().owner_email
        token = gmail.access_token(session)
    except gmail.GmailUnavailable as exc:
        raise HTTPException(503, "Connect or reconnect Gmail before sending") from exc

    check_gates(policy, control(session, lock=True), automatic=automatic)
    item = get_application(session, application_id, lock=True)
    if item.status not in statuses:
        raise HTTPException(409, "This application is not approved or has already been attempted")
    listing = current_listing(session, item.posting_id)
    cv, draft = application_materials(session, item)
    package = package_digest(item, listing)
    if item.status == "approved":
        if item.approved_package != package:
            raise HTTPException(409, "Approval is stale. Review and approve the current package.")
    else:
        prepared = session.get(PreparationResult, item.posting_id)
        if (
            not automatic
            or not item.prepared_by_worker
            or not prepared
            or prepared.status != "auto_ready"
            or item.package_key != package
        ):
            raise HTTPException(409, "Package is awaiting owner review")
    if automatic:
        potential_duplicate = session.scalar(
            select(Application.id)
            .where(
                Application.id != item.id,
                func.lower(Application.company) == item.company.lower(),
                func.lower(Application.title) == item.title.lower(),
            )
            .limit(1)
        )
        if potential_duplicate:
            raise HTTPException(
                422,
                "Potential duplicate company and role. Review application history before sending.",
            )
        if item.manual_only or listing.match.score < policy.minimum_score:
            raise HTTPException(
                422, "Application requires manual review or a higher technical score"
            )
        board = session.get(
            CompanySource, (listing.job.source.kind, listing.job.source.key), with_for_update=True
        )
        if not board or not board.enabled:
            raise HTTPException(422, "The employer source is disabled or unverified")
        address, _ = resolve_destination(listing.job.description, board.official_domain)
        if address != item.recipient:
            raise HTTPException(422, "Recruitment destination requires owner review")
    if not reserve_dispatch(session, policy.daily_limit, item.company):
        raise HTTPException(429, "Daily application limit reached")

    message = build_message(item, cv, draft, sender=sender)
    item.send_started_at = datetime.now(UTC)
    actor = "automation" if automatic else "owner"
    move(
        session,
        item,
        "sending",
        actor,
        f"Reserved one delivery attempt for {message['Message-ID']}",
    )
    session.commit()

    try:
        with gmail.client() as http:
            message_id, thread_id = send_and_verify(http, token, message)
    except (
        httpx.HTTPError,
        gmail.GmailUnavailable,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        item = get_application(session, application_id, lock=True)
        if item.status == "sending":
            move(
                session,
                item,
                "uncertain",
                actor,
                "Gmail send or verification did not complete. Check Sent manually.",
            )
    else:
        item = get_application(session, application_id, lock=True)
        if item.status in {"sending", "uncertain"}:
            item.gmail_message_id = message_id
            item.gmail_thread_id = thread_id
            move(session, item, "submitted", actor, f"Verified Gmail Sent message {message_id}")
    session.commit()
    return ApplicationView.model_validate(item)


@router.post("/{application_id}/send")
def send(application_id: int, request: Request, session: Database) -> ApplicationView:
    require_owner(request)
    return dispatch(session, application_id, automatic=False)


def process_applications() -> None:
    engine = get_engine()
    with Session(engine) as session:
        sending = session.scalars(
            select(Application)
            .where(
                Application.status == "sending",
                Application.send_started_at < datetime.now(UTC) - timedelta(minutes=5),
            )
            .with_for_update(skip_locked=True)
        )
        for item in sending:
            move(
                session,
                item,
                "uncertain",
                "system",
                "Interrupted delivery. Verify against Gmail Sent manually.",
            )
        session.commit()
        policy = DeliveryPolicy.load()
        flags = control(session)
        if not (policy.auto_enabled and flags.auto_authorized) or policy.dry_run or flags.paused:
            return
        candidates = list(
            session.scalars(
                select(Application.id)
                .where(
                    Application.manual_only.is_(False),
                    or_(
                        Application.next_attempt_at.is_(None),
                        Application.next_attempt_at <= datetime.now(UTC),
                    ),
                    or_(
                        Application.status == "approved",
                        and_(
                            Application.status == "draft",
                            Application.package_key.is_not(None),
                            Application.posting_id.in_(
                                select(PreparationResult.posting_id).where(
                                    PreparationResult.status == "auto_ready"
                                )
                            ),
                        ),
                    ),
                )
                .order_by(Application.id)
                .limit(100)
            )
        )

    for application_id in candidates:
        try:
            with Session(engine) as session:
                dispatch(session, application_id, automatic=True)
        except HTTPException as exc:
            if exc.status_code in {403, 429, 503}:
                logger.info("Automatic delivery stopped with status %s", exc.status_code)
                break
            if exc.status_code not in {409, 422}:
                raise
            with Session(engine) as session:
                item = get_application(session, application_id, lock=True)
                if item.status in {"draft", "approved"}:
                    item.queue_reason = str(exc.detail)
                    item.queue_attempts += 1
                    item.next_attempt_at = datetime.now(UTC) + timedelta(
                        hours=min(24, 2 ** min(item.queue_attempts, 5))
                    )
                    session.commit()


class PauseApplications(ProfileModel):
    paused: bool
    confirmation: str = ""


@router.put("/automation/pause")
def set_pause(value: PauseApplications, request: Request, session: Database) -> Automation:
    require_owner(request)
    if not value.paused and value.confirmation != "RESUME APPLICATIONS":
        raise HTTPException(422, "Confirm resuming application delivery")
    flags = control(session, lock=True)
    if flags.paused != value.paused:
        flags.paused = value.paused
        record(
            session,
            "automation",
            "Owner paused applications" if value.paused else "Owner resumed applications",
        )
    session.commit()
    return automation_state(session)


@router.post("/{application_id:int}/reconcile")
def reconcile(application_id: int, session: Database) -> ApplicationView:
    item = get_application(session, application_id)
    if item.status != "uncertain" or not item.recipient:
        raise HTTPException(409, "Only uncertain email attempts can be reconciled")
    ref = message_reference(item)
    try:
        token = gmail.access_token(session)
        with gmail.client() as http:
            found = gmail.api_get(
                http, token, "messages", q=f"in:sent rfc822msgid:{ref[1:-1]}", maxResults=2
            )
            copies = found.get("messages", [])
            if len(copies) != 1:
                raise HTTPException(
                    409, "No unique Sent copy found. Keep this application uncertain."
                )
            mid, tid = verify_sent_copy(
                http, token, copies[0]["id"], copies[0]["threadId"], ref, item.recipient
            )
    except (gmail.GmailUnavailable, httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            503, "Gmail evidence unavailable. Reconnect or review Sent manually."
        ) from exc
    item = get_application(session, application_id, lock=True)
    if item.status != "uncertain":
        raise HTTPException(409, "Application changed during reconciliation")
    item.gmail_message_id, item.gmail_thread_id = mid, tid
    move(
        session,
        item,
        "submitted",
        "owner",
        "Reconciled verified Gmail Sent copy. Employer receipt unknown.",
    )
    session.commit()
    return ApplicationView.model_validate(item)
