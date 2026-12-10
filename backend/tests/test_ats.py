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


def test_ashby_keeps_public_jobs_and_never_infers_remote_country():
    from app.discovery.ats import AshbyAdapter

    posting = {
        "id": "posting-1",
        "title": "Backend intern",
        "jobUrl": "https://jobs.ashbyhq.com/example/1",
        "descriptionPlain": "Python APIs",
        "workplaceType": "Remote",
        "employmentType": "Intern",
        "publishedAt": "2026-01-01T00:00:00Z",
    }
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "jobs": [posting, {**posting, "id": "hidden", "isListed": False}],
                },
            )
        )
    ) as client:
        (job,) = AshbyAdapter().discover(
            SourceSpec(kind="ashby", key="example", company="Example"), client
        )
    assert job.workplace == "remote"
    assert job.eligible_countries is None


def test_smartrecruiters_morocco_search_merges_french_and_english_results():
    from app.discovery.ats import SmartRecruitersAdapter

    seen = []

    def handler(request):
        if request.url.path.endswith("/postings"):
            assert request.url.params["country"] == "ma"
            assert request.url.params["language"] == "en,fr"
            seen.append(request.url.params["q"])
            return httpx.Response(
                200,
                json={
                    "totalFound": 1,
                    "content": [
                        {"id": "1", "name": "Stage backend", "location": {"city": "Casablanca"}}
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "name": "Stage backend",
                "postingUrl": "https://jobs.smartrecruiters.com/example/1",
                "jobAd": {"sections": {"jobDescription": {"text": "<p>Python</p>"}}},
                "location": {
                    "city": "Casablanca",
                    "country": "ma",
                    "remote": False,
                    "hybrid": False,
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        (job,) = SmartRecruitersAdapter().discover(
            SourceSpec(kind="smartrecruiters_ma", key="example", company="Example"), client
        )
    assert seen == ["stage", "intern", "internship"]
    assert job.workplace == "onsite"
    assert job.description.strip() == "Python"
