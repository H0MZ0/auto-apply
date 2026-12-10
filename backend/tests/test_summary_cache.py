from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from app.discovery import matching
from app.discovery.models import Posting
from app.discovery.schema import Internship, SourceSpec
from app.profile import Profile


def test_summary_reuses_results_and_expires_with_the_listing():
    job = Internship(
        source=SourceSpec(kind="ashby", key="cache", company="Fixture"),
        external_id="cache",
        url="https://jobs.ashbyhq.com/cache/test",
        title="Backend internship",
        description="Paid internship. 4 months.",
        workplace="remote",
        eligible_countries=["MA"],
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    posting = Posting(id=200, active=True, material_version=1, document=job.model_dump(mode="json"))
    profile = Profile(revision=1)
    with patch.object(matching, "listing", wraps=matching.listing) as compute:
        assert matching.listing_summary(posting, profile, None).match.status == "eligible"
        matching.listing_summary(posting, profile, None)
        assert compute.call_count == 1
        profile.revision = 2
        matching.listing_summary(posting, profile, None)
        assert compute.call_count == 2
        posting.active = False
        assert matching.listing_summary(posting, profile, None).match.status == "excluded"
        assert compute.call_count == 3
