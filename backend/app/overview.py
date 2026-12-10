from datetime import UTC, datetime, timedelta
from heapq import nlargest

from fastapi import APIRouter
from sqlalchemy import func, select

from app.applications.models import Application
from app.discovery.matching import Listing, listing, preferred_sort
from app.discovery.models import Posting, PostingReview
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
            item: Listing = listing(posting, profile, review)
            if item.match.status == "excluded":
                continue
            counts[item.match.status] += 1
            if posting.first_seen_at >= cutoff:
                counts["new_this_week"] += 1
            item.job.description = item.job.description[:500]
            yield item

    recent = nlargest(5, visible(), key=lambda item: preferred_sort(item, profile.preferences))
    applications = dict(
        session.execute(
            select(Application.status, func.count())
            .group_by(Application.status)
            .order_by(Application.status)
        ).all()
    )
    return {
        **counts,
        "applications": applications,
        "worker_healthy": worker_healthy(session),
        "recent": recent,
    }
