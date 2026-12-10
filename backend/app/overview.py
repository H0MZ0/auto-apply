from datetime import UTC, datetime, timedelta
from heapq import nlargest

from fastapi import APIRouter
from sqlalchemy import func, select

from app.applications.models import Application, ApplicationControl, PreparationResult
from app.discovery.matching import Listing, listing_summary, preferred_sort
from app.discovery.models import CompanySource, Posting, PostingReview
from app.discovery.service import distinct_postings
from app.operations import worker_healthy
from app.profile import Database, read_profile

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/overview")
def overview(session: Database) -> dict:
    profile = read_profile(session)
    counts = {"eligible": 0, "review": 0, "new_this_week": 0}
    cutoff = datetime.now(UTC) - timedelta(days=7)
    query = distinct_postings(candidates_only=True).outerjoin(
        PostingReview, PostingReview.url_hash == Posting.url_hash
    )

    def visible():
        for posting, review in session.execute(
            query.add_columns(PostingReview)
            .where(Posting.active.is_(True))
            .execution_options(yield_per=200)
        ):
            item: Listing = listing_summary(posting, profile, review)
            if item.match.status == "excluded":
                continue
            counts[item.match.status] += 1
            if posting.first_seen_at >= cutoff:
                counts["new_this_week"] += 1
            yield item

    recent = nlargest(5, visible(), key=lambda item: preferred_sort(item, profile.preferences))
    applications = dict(
        session.execute(
            select(Application.status, func.count())
            .group_by(Application.status)
            .order_by(Application.status)
        ).all()
    )
    flags = session.get(ApplicationControl, 1)
    active, healthy, last_scan = session.execute(
        select(
            func.count(),
            func.count().filter(
                CompanySource.failure_streak == 0,
                CompanySource.last_success_at >= datetime.now(UTC) - timedelta(days=1),
            ),
            func.max(CompanySource.last_success_at),
        ).where(CompanySource.enabled)
    ).one()
    from app.inbox import InboxMessage

    outcomes = dict(
        session.execute(
            select(
                InboxMessage.kind, func.count(func.distinct(InboxMessage.application_id))
            ).group_by(InboxMessage.kind)
        ).all()
    )
    prep = dict(
        session.execute(
            select(PreparationResult.status, func.count())
            .join(Posting)
            .where(Posting.active)
            .group_by(PreparationResult.status)
        ).all()
    )
    return {
        **counts,
        "paused": bool(flags and flags.paused),
        "preparation_enabled": bool(flags and flags.preparation_enabled),
        "active_sources": active,
        "healthy_sources": healthy,
        "last_scan": last_scan,
        "preparation": prep,
        "outcomes": outcomes,
        "applications": applications,
        "worker_healthy": worker_healthy(session),
        "recent": recent,
    }
