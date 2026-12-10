import hmac
import json
import os
import re
from datetime import UTC, datetime
from hashlib import sha256

import httpx
from fastapi import HTTPException, Request
from pydantic import EmailStr, Field, TypeAdapter, ValidationError

from app.applications.delivery import (
    DeliveryPolicy,
    check_gates,
    control,
    require_owner,
    reserve_dispatch,
)
from app.applications.models import Application
from app.applications.readiness import current_listing
from app.applications.tracking import ApplicationView, get_application, move, router
from app.discovery.ats import fetch_json
from app.discovery.matching import get_listing
from app.discovery.models import Posting
from app.documents import Document
from app.profile import Database, ProfileModel, read_profile

SUPPORTED_FIELDS = {"first_name", "last_name", "email", "resume"}
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,120}")


class FormRequest(ProfileModel):
    cv_id: int = Field(gt=0)


class ConfirmForm(FormRequest):
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmation: str


class FormPreview(ProfileModel):
    ready: bool
    blockers: list[str]
    fields: list[str]
    source_url: str
    fingerprint: str | None = None
    live_available: bool


def form_requirements(payload: dict) -> tuple[set[str], list[str]]:
    if any(
        payload.get(field)
        for field in (
            "captcha_required",
            "requires_captcha",
            "requires_mfa",
            "authentication_required",
        )
    ):
        return set(), ["The employer requires a human authentication challenge."]
    questions = payload.get("questions")
    if not isinstance(questions, list):
        return set(), ["The employer did not publish a usable form schema."]
    fields = set(SUPPORTED_FIELDS)
    blockers = []
    for question in questions + (payload.get("location_questions") or []):
        names = {field.get("name") for field in question.get("fields", [])}
        if question.get("required") and (not names or not names <= SUPPORTED_FIELDS):
            blockers.append(str(question.get("label") or "An answer requires manual review")[:200])
        if names & SUPPORTED_FIELDS and any(
            field.get("type") not in {"input_text", "input_file"}
            for field in question.get("fields", [])
            if field.get("name") in SUPPORTED_FIELDS
        ):
            blockers.append("The employer uses an unsupported format for a core application field.")
    if any(
        payload.get(name)
        for name in (
            "compliance",
            "data_compliance",
            "demographic_questions",
            "employment_questions",
            "education_questions",
        )
    ):
        blockers.append("Employer compliance or disclosures require manual review.")
    deadline = payload.get("application_deadline")
    if deadline and datetime.fromisoformat(deadline.replace("Z", "+00:00")) <= datetime.now(UTC):
        blockers.append("The employer’s application deadline has passed.")
    return fields, blockers


def authorized_key(board: str) -> str | None:
    if os.getenv("GREENHOUSE_AUTHORIZED_BOARD") != board:
        return None
    return os.getenv("GREENHOUSE_BOARD_API_KEY") or None


def inspect_form(
    session: Database, item: Application, cv_id: int
) -> tuple[FormPreview, dict, Document, str]:
    if not item.posting_id:
        raise HTTPException(422, "The application must be linked to its original internship")
    posting = get_listing(item.posting_id, session)
    original = session.get(Posting, item.posting_id)
    if original is None or original.url_hash != item.url_hash:
        raise HTTPException(409, "The original posting changed before delivery")
    current_listing(session, item.posting_id, lock=False)
    source = posting.job.source
    if source.kind != "greenhouse":
        raise HTTPException(422, "Use the original employer form for this source")
    external_id = posting.job.external_id
    if not external_id.isdigit() or not IDENTIFIER.fullmatch(source.key):
        raise HTTPException(422, "The employer posting identifier is invalid")
    cv = session.get(Document, cv_id)
    profile = read_profile(session)
    if (
        cv is None
        or cv.kind != "cv"
        or cv.posting_id != item.posting_id
        or cv.source_revision != posting.source_revision
        or cv.profile_revision != profile.revision
        or not cv.content.startswith(b"%PDF-")
    ):
        raise HTTPException(422, "Choose a current CV generated for this posting")

    endpoint = f"https://boards-api.greenhouse.io/v1/boards/{source.key}/jobs/{external_id}"
    try:
        with httpx.Client(timeout=20, trust_env=False) as client:
            payload = fetch_json(client, endpoint, {"questions": "true"})
        fields, blockers = form_requirements(payload)
        if str(payload.get("id")) != external_id:
            blockers.append("The employer returned a different posting.")
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(502, "The employer form could not be verified") from exc

    facts = {fact.kind: fact.value for fact in profile.facts if fact.verified}
    answers = {
        name: facts.get(kind)
        for name, kind in {
            "first_name": "given_name",
            "last_name": "family_name",
            "email": "email",
        }.items()
    }
    if not all(answers.values()):
        blockers.append(
            "Verify the candidate’s given name, family name, and email before continuing."
        )
    else:
        try:
            answers["email"] = TypeAdapter(EmailStr).validate_python(answers["email"])
        except ValidationError:
            blockers.append("The verified candidate email is invalid.")
    fingerprint = sha256(
        json.dumps(
            {
                "url": endpoint,
                "questions": payload.get("questions"),
                "cv_id": cv.id,
                "source_revision": posting.source_revision,
                "profile_revision": profile.revision,
                "answers": answers,
                "verification": posting.verification.model_dump(mode="json")
                if posting.verification
                else None,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return (
        FormPreview(
            ready=not blockers,
            blockers=blockers,
            fields=sorted(fields),
            source_url=str(posting.job.url),
            fingerprint=fingerprint if not blockers else None,
            live_available=bool(
                authorized_key(source.key)
                and not DeliveryPolicy.load().dry_run
                and not control(session).paused
            ),
        ),
        answers,
        cv,
        endpoint,
    )


@router.post("/{application_id}/greenhouse/preview")
def preview_form(application_id: int, value: FormRequest, session: Database) -> FormPreview:
    item = get_application(session, application_id)
    if item.status not in {"draft", "pending_review", "approved", "dry_run"}:
        raise HTTPException(409, "This application has already been attempted or closed")
    preview, _, _, _ = inspect_form(session, item, value.cv_id)
    return preview


@router.post("/{application_id}/greenhouse/send")
def deliver_form(
    application_id: int, value: ConfirmForm, request: Request, session: Database
) -> ApplicationView:
    require_owner(request)
    policy = DeliveryPolicy.load()
    check_gates(policy, control(session), automatic=False)
    if value.confirmation != "SEND AUTHORIZED FORM":
        raise HTTPException(422, "Confirm live form delivery explicitly")
    item = get_application(session, application_id)
    if item.status not in {"draft", "pending_review", "approved", "dry_run"}:
        raise HTTPException(409, "This application has already been attempted or closed")
    preview, answers, cv, endpoint = inspect_form(session, item, value.cv_id)
    if (
        not preview.ready
        or not preview.fingerprint
        or not hmac.compare_digest(preview.fingerprint, value.fingerprint)
    ):
        raise HTTPException(
            422, "Review the current employer form and resolve all required answers"
        )
    source = get_listing(item.posting_id, session).job.source
    key = authorized_key(source.key)
    if not key:
        raise HTTPException(403, "This employer board has not authorized application submission")
    check_gates(policy, control(session, lock=True), automatic=False)
    item = get_application(session, application_id, lock=True)
    session.refresh(item)
    session.refresh(cv)
    final_listing = current_listing(session, item.posting_id)
    if (
        cv.source_revision != final_listing.source_revision
        or cv.profile_revision != read_profile(session).revision
    ):
        raise HTTPException(409, "The candidate profile changed during form review")
    if item.status not in {"draft", "pending_review", "approved", "dry_run"}:
        raise HTTPException(409, "This application has already been attempted or closed")
    if not reserve_dispatch(session, policy.daily_limit, item.company):
        raise HTTPException(429, "Daily application limit reached")
    attachment = cv.content
    item.cv_id = cv.id
    item.send_started_at = datetime.now(UTC)
    move(
        session,
        item,
        "sending",
        "owner",
        "Owner confirmed employer-authorized Greenhouse form submission",
    )
    session.commit()

    evidence = None
    try:
        with httpx.Client(timeout=20, trust_env=False, follow_redirects=False) as client:
            response = client.post(
                endpoint,
                auth=(key, ""),
                data=answers,
                files={"resume": ("CV.pdf", attachment, "application/pdf")},
            )
            response.raise_for_status()
            body = response.json()
            receipt = body.get("application_id")
            if isinstance(receipt, (str, int)) and IDENTIFIER.fullmatch(str(receipt)):
                evidence = str(receipt)
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    item = get_application(session, application_id, lock=True)
    if item.status == "sending":
        if evidence is None:
            move(
                session,
                item,
                "uncertain",
                "greenhouse",
                "No application receipt could be verified. Review manually before any further action.",
            )
        else:
            move(
                session,
                item,
                "submitted",
                "greenhouse",
                f"Employer API returned application receipt {evidence}",
            )
    session.commit()
    return ApplicationView.model_validate(item)
