import httpx

from app.discovery.ats import GreenhouseAdapter, LeverAdapter
from app.discovery.schema import SourceSpec


def test_greenhouse_decodes_description_and_preserves_unknown_pay():
    def handler(request):
        assert request.url.host == "boards-api.greenhouse.io"
        assert request.url.params["content"] == "true"
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 4,
                        "title": "Intern",
                        "absolute_url": "https://example.org/job",
                        "content": "&lt;p&gt;Build APIs&lt;/p&gt;",
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        (job,) = GreenhouseAdapter().discover(
            SourceSpec(kind="greenhouse", key="example", company="Example"), client
        )
    assert job.external_id == "4"
    assert job.description == "Build APIs"
    assert job.paid is None


def test_lever_eu_paginates_and_includes_requirements():
    posting = {
        "id": "one",
        "text": "Backend internship",
        "hostedUrl": "https://jobs.eu.lever.co/example/one",
        "descriptionPlain": "Build APIs",
        "workplaceType": "remote",
        "lists": [{"text": "Requirements", "content": "<ul><li>Python</li></ul>"}],
    }

    def handler(request):
        assert request.url.host == "api.eu.lever.co"
        skip = int(request.url.params["skip"])
        return httpx.Response(
            200, json=[{**posting, "id": str(index)} for index in range(skip, min(skip + 100, 101))]
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        jobs = LeverAdapter().discover(
            SourceSpec(kind="lever_eu", key="example", company="Example"), client
        )
    assert len(jobs) == 101
    assert jobs[-1].external_id == "100"
    assert "Requirements: Python" in jobs[-1].description
    assert jobs[-1].workplace == "remote"
