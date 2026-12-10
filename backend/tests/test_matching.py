from app.discovery.matching import deterministic_match
from app.discovery.schema import Internship
from app.profile import Fact, Profile


def test_matching_uses_verified_facts_and_distinguishes_java_from_javascript():
    job = Internship.model_validate(
        {
            "source": {"kind": "greenhouse", "key": "test", "company": "Example"},
            "external_id": "123",
            "title": "Backend internship",
            "url": "https://example.org",
            "description": "Required: JavaScript and Docker.",
            "paid": True,
            "duration_months": 5,
            "workplace": "remote",
            "eligible_countries": ["MA"],
        }
    )
    profile = Profile(
        facts=[
            Fact(kind="skill", value="Java", verified=True),
            Fact(kind="skill", value="JavaScript", verified=False),
            Fact(kind="skill", value="Docker", verified=True),
        ]
    )
    match = deterministic_match(job, profile, active=True)
    assert match.status == "review"
    assert match.matching_skills == ["Docker"]
    assert match.missing_skills == ["JavaScript"]
    assert match.score == 40
    assert "Verify mandatory skill: JavaScript" in match.reasons
