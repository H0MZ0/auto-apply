import pytest
from pydantic import ValidationError

from app.discovery.schema import Internship

SAMPLE = {
    "source": {"kind": "greenhouse", "key": "example", "company": "Example"},
    "external_id": "123",
    "url": "https://example.org/jobs/123",
    "title": "Backend Intern",
    "description": "Build APIs.",
}


def test_unknown_eligibility_is_retained_and_evidence_roundtrips():
    job = Internship(**SAMPLE, evidence={"location": "Department career board"})
    assert job.paid is job.duration_months is job.eligible_countries is None
    assert Internship.model_validate_json(job.model_dump_json()) == job


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "http://example.org", "https://user@example.org"]
)
def test_rejects_insecure_source_links(url):
    with pytest.raises(ValidationError):
        Internship(**{**SAMPLE, "url": url})
