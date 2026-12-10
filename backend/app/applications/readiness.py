from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.discovery.matching import Listing, listing
from app.discovery.models import Posting, PostingReview
from app.profile import CandidateRecord, read_profile


def current_listing(session: Session, posting_id: int, *, lock: bool = True) -> Listing:
    """Serialize the final reservation with employer updates and changes to owner evidence."""
    posting = session.get(Posting, posting_id, populate_existing=True, with_for_update=lock)
    if posting is None:
        raise HTTPException(409, "Original listing is unavailable")
    session.get(CandidateRecord, 1, populate_existing=True, with_for_update=lock)
    review = session.get(
        PostingReview, posting.url_hash, populate_existing=True, with_for_update=lock
    )
    current = listing(posting, read_profile(session), review)
    issues = list(current.match.reasons)
    if current.job.paid is not True:
        issues.append("Confirm that this internship is paid.")
    if (current.job.duration_months or current.job.duration_min or 0) < 4:
        issues.append("Confirm a commitment of at least four months.")
    if posting.last_seen_at < datetime.now(UTC) - timedelta(hours=48):
        issues.append("Source observation is older than 48 hours. Refresh the listing.")
    if issues or current.match.status != "eligible":
        raise HTTPException(422, " ".join(issues) or "Eligibility is unverified.")
    return current
