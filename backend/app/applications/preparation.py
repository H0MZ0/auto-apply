"""Local-only preparation. One transaction per posting, with a durable result for each input version."""

import re

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.applications.delivery import DeliveryPolicy
from app.applications.destination import resolve_destination
from app.applications.models import Application, ApplicationControl, PreparationResult
from app.applications.submission import application_materials, build_message, package_digest
from app.applications.tracking import create_application, move
from app.db import get_engine
from app.discovery.eligibility import fold
from app.discovery.matching import document_profile, listing
from app.discovery.models import CompanySource, Posting, PostingReview
from app.documents import Document, generate_cv, generate_draft
from app.profile import read_profile


def prepare_next(session: Session) -> bool:
    flags = session.get(ApplicationControl, 1)
    if not flags or not flags.preparation_enabled:
        return False
    profile = read_profile(session)
    # A changed posting, candidate, owner review or employer domain re-opens its local assessment.
    rec = PreparationResult
    query = (
        select(Posting, CompanySource, PostingReview)
        .join(
            CompanySource,
            and_(
                CompanySource.kind == Posting.source_kind, CompanySource.key == Posting.source_key
            ),
        )
        .outerjoin(PostingReview, Posting.url_hash == PostingReview.url_hash)
        .outerjoin(rec, rec.posting_id == Posting.id)
        .where(
            CompanySource.enabled,
            Posting.active,
            Posting.internship_candidate,
            or_(
                rec.posting_id.is_(None),
                rec.material_version != Posting.material_version,
                rec.profile_revision != profile.revision,
                rec.review_stamp.is_distinct_from(PostingReview.verified_at),
                rec.domain.is_distinct_from(CompanySource.official_domain),
            ),
        )
        .order_by(Posting.last_seen_at.desc(), Posting.id)
        .limit(1)
        .with_for_update(of=Posting, skip_locked=True)
    )
    row = session.execute(query).first()
    if row is None:
        return False
    posting, board, review = row
    viewed = listing(posting, profile, review)
    job = viewed.job
    existing_id = session.scalar(
        select(Application.id)
        .where(or_(Application.url_hash == posting.url_hash, Application.posting_id == posting.id))
        .limit(1)
    )
    item = None
    if existing_id:
        item = session.scalar(
            select(Application)
            .where(Application.id == existing_id)
            .with_for_update(skip_locked=True)
        )
        if item is None:
            # A dispatcher holding the application may be waiting for this posting. Release it and revisit later.
            session.rollback()
            return False
    result = session.merge(
        rec(
            posting_id=posting.id,
            material_version=posting.material_version,
            profile_revision=profile.revision,
            review_stamp=review.verified_at if review else None,
            domain=board.official_domain,
            status="blocked",
            detail="",
        )
    )
    if item:
        result.application_id = item.id
    if item and (
        not item.prepared_by_worker
        or item.status not in {"draft", "pending_review", "approved"}
        or item.manual_only
    ):
        result.status, result.detail = (
            "tracked",
            "Existing application or manual-only decision retained.",
        )
    else:
        # Invalidate previous worker readiness even when re-evaluation cannot build a package.
        if item:
            item.package_key = item.approved_package = None
            move(
                session,
                item,
                "draft",
                "preparation",
                "Inputs changed; prior package authorization invalidated.",
            )
        address, quote = resolve_destination(job.description, board.official_domain)
        kinds = {fact.kind for fact in profile.facts if fact.verified}
        blockers = list(viewed.match.reasons)
        if viewed.match.status != "eligible" and not blockers:
            blockers.append("Eligibility requires owner verification.")
        if not {"email", "name"} <= kinds:
            blockers.append("Verify a candidate name and primary email.")
        if not address:
            blockers.append(quote)
        if not blockers:
            lang = (
                "fr"
                if "fr" in profile.preferences.languages
                and (
                    "en" not in profile.preferences.languages
                    or re.search(r"\b(?:stage|stagiaire|pfe)\b", fold(job.title))
                )
                else "en"
            )
            try:
                tailored = document_profile(session, posting, profile, viewed)
                pdf = generate_cv(tailored, lang, job.title + "\n" + job.description)
                draft = generate_draft(tailored, job, lang, "email")
            except ValueError:
                blockers.append(
                    "Correct the verified contact details or shorten the CV to fit one page."
                )
        if blockers:
            result.detail = " ".join(blockers)
            if item:
                item.queue_reason = result.detail
        else:
            if not item:
                item = create_application(
                    session,
                    dict(
                        posting_id=posting.id,
                        url_hash=posting.url_hash,
                        url=str(job.url),
                        title=job.title,
                        company=job.source.company,
                        prepared_by_worker=True,
                        status="draft",
                    ),
                    "preparation",
                    "Prepared from a published employer vacancy.",
                )
            if item is None:
                result.status, result.detail = (
                    "tracked",
                    "Application already exists for this vacancy.",
                )
            else:
                common = dict(
                    posting_id=posting.id,
                    profile_revision=profile.revision,
                    source_revision=posting.revision(),
                    language=lang,
                )
                cv = Document(**common, kind="cv", content_type="application/pdf", content=pdf)
                email = Document(
                    **common,
                    kind="email",
                    content_type="application/json",
                    content=draft.model_dump_json().encode(),
                )
                session.add_all([cv, email])
                session.flush()
                item.cv_id, item.email_id = cv.id, email.id
                item.recipient, item.recipient_evidence, item.destination_quote = (
                    address,
                    str(job.url),
                    quote,
                )
                item.queue_reason = item.next_attempt_at = None
                item.package_key = package_digest(item, viewed)
                checked_cv, checked_draft = application_materials(session, item)
                build_message(item, checked_cv, checked_draft).as_bytes()
                policy = DeliveryPolicy.load()
                auto = (
                    policy.auto_enabled
                    and flags.auto_authorized
                    and not policy.dry_run
                    and not flags.paused
                    and viewed.match.score >= policy.minimum_score
                )
                move(
                    session,
                    item,
                    "draft" if auto else "pending_review",
                    "preparation",
                    "Current CV, email and published destination assembled. Local MIME simulation passed.",
                )
                result.status, result.detail, result.application_id = (
                    "auto_ready" if auto else "awaiting_review",
                    quote,
                    item.id,
                )
    session.commit()
    return True


def prepare_recent() -> dict:
    processed = 0
    for _ in range(12):
        with Session(get_engine()) as session:
            if not prepare_next(session):
                break
            processed += 1
    return {"processed": processed}
