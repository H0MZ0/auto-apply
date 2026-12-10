from app.discovery.eligibility import assess, canonical_url
from app.discovery.schema import Internship
from app.profile import Preferences


def job(**fields):
    return Internship.model_validate(
        {
            "source": {"kind": "lever", "key": "example", "company": "Example"},
            "external_id": "1",
            "url": "https://example.org/1",
            "title": "Stage développeur backend",
            "description": "API",
            "paid": True,
            "duration_months": 5,
            "workplace": "remote",
            "eligible_countries": ["MA"],
            **fields,
        }
    )


def test_bilingual_role_and_verified_requirements():
    assert assess(job(), Preferences()).status == "eligible"
    review = assess(job(paid=None, eligible_countries=None, duration_months=None), Preferences())
    assert review.status == "review"
    assert len(review.review) == 3
    assert assess(job(eligible_countries=["US"]), Preferences()).status == "excluded"
    assert assess(job(), Preferences(), active=False).status == "excluded"
    assert assess(job(title="Internal Audit Manager"), Preferences()).status == "excluded"


def test_canonical_url_keeps_identity_parameters_and_drops_tracking():
    assert canonical_url("https://Example.org/jobs/?utm_source=foo&gh_jid=5#x") == (
        "https://example.org/jobs?gh_jid=5"
    )


def test_duplicate_selection_prefers_active_source_and_keeps_distinct_urls():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.db import Base
    from app.discovery.models import Posting
    from app.discovery.service import distinct_postings

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for index, key, active in [(1, "same", False), (2, "same", True), (3, "different", True)]:
            session.add(
                Posting(
                    id=index,
                    source_kind="lever",
                    source_key="example",
                    external_id=str(index),
                    document={},
                    canonical_url=f"https://example.org/{key}",
                    url_hash=key,
                    active=active,
                )
            )
        session.commit()
        assert {posting.id for posting in session.scalars(distinct_postings())} == {2, 3}
