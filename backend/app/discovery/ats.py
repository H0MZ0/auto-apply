import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from time import monotonic, sleep
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.discovery.eligibility import INTERNSHIP, fold
from app.discovery.schema import Internship, SourceAdapter, SourceSpec

scan_deadline = ContextVar("scan_deadline", default=None)


invalid_rows = ContextVar("invalid_rows", default=0)


@contextmanager
def isolate_row():
    try:
        yield
    except (ValueError, TypeError, KeyError, AttributeError):
        invalid_rows.set(invalid_rows.get() + 1)


def rows(payload):
    if not isinstance(payload, list):
        raise ValueError("Expected a board posting list")
    return payload


def fetch_json(client: httpx.Client, url: str, params: dict[str, str | int]) -> Any:
    deadline = scan_deadline.get() or monotonic() + 60
    for attempt in range(3):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ValueError("Source scan exceeded its time budget")
        try:
            return _read_json(client, url, params, remaining, deadline)
        except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError) as exc:
            delay = 2**attempt
            if isinstance(exc, httpx.HTTPStatusError):
                if exc.response.status_code not in {429, 502, 503, 504}:
                    raise
                header = exc.response.headers.get("Retry-After")
                if header:
                    if header.isdecimal():
                        requested = float(header)
                    else:
                        try:
                            requested = (
                                parsedate_to_datetime(header) - datetime.now(UTC)
                            ).total_seconds()
                        except (TypeError, ValueError, OverflowError):
                            raise exc from None
                    delay = max(delay, requested)
            if attempt == 2 or delay > min(8, deadline - monotonic()):
                raise
            sleep(delay)


def _read_json(client, url, params, remaining, deadline):
    with client.stream(
        "GET", url, params=params, follow_redirects=False, timeout=min(remaining, 20)
    ) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes(chunk_size=64 * 1024):
            if monotonic() > deadline:
                raise ValueError("Source scan exceeded its time budget")
            data.extend(chunk)
            if len(data) > 24 * 1024 * 1024:
                raise ValueError("Source returned more than 24 MiB")
    return json.loads(data)


def html_text(html: str) -> str:
    return BeautifulSoup(unescape(html), "html.parser").get_text(" ", strip=True)


class GreenhouseAdapter:
    def discover(self, source: SourceSpec, client: httpx.Client) -> list[Internship]:
        payload = fetch_json(
            client,
            f"https://boards-api.greenhouse.io/v1/boards/{source.key}/jobs",
            {"content": "true"},
        )
        jobs = []
        for job in rows(payload["jobs"]):
            with isolate_row():
                jobs.append(
                    Internship(
                        source=source,
                        external_id=str(job["id"]),
                        url=job["absolute_url"],
                        title=job["title"],
                        description=html_text(job.get("content") or "")[:40_000],
                        location=((job.get("location") or {}).get("name") or "")[:300] or None,
                    )
                )
        return jobs


class LeverAdapter:
    def discover(self, source: SourceSpec, client: httpx.Client) -> list[Internship]:
        host = "api.eu.lever.co" if source.kind == "lever_eu" else "api.lever.co"
        page_size = 100
        jobs: list[Internship] = []
        for skip in range(0, 2000, page_size):
            page = fetch_json(
                client,
                f"https://{host}/v0/postings/{source.key}",
                {"mode": "json", "limit": page_size, "skip": skip},
            )
            if not isinstance(page, list):
                raise ValueError("Lever response must contain a posting list")
            for job in page:
                with isolate_row():
                    jobs.append(self._normalize(source, job))
            if len(page) < page_size:
                return jobs
        raise ValueError("Lever board exceeded the supported pagination limit")

    @staticmethod
    def _normalize(source: SourceSpec, job: dict) -> Internship:
        sections = [job.get("descriptionPlain") or html_text(job.get("description") or "")]
        sections.extend(
            f"{part.get('text', '')}: {html_text(part.get('content') or '')}"
            for part in job.get("lists") or []
        )
        sections.append(job.get("additionalPlain") or html_text(job.get("additional") or ""))
        workplace = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}.get(
            job.get("workplaceType")
        )
        location = (job.get("categories") or {}).get("location") or ""
        return Internship(
            source=source,
            external_id=job["id"],
            url=job["hostedUrl"],
            title=job["text"],
            description="\n".join(filter(None, sections))[:40_000],
            location=location[:300] or None,
            workplace=workplace,
            evidence={"workplace": job["workplaceType"]} if workplace else {},
        )


class SmartRecruitersAdapter:
    def discover(self, source: SourceSpec, client: httpx.Client) -> list[Internship]:
        endpoint = f"https://api.smartrecruiters.com/v1/companies/{source.key}/postings"
        summaries: dict[str, dict] = {}
        for keyword in ("stage", "intern", "internship"):
            for offset in range(0, 2000, 100):
                params: dict[str, str | int] = {
                    "q": keyword,
                    "destination": "PUBLIC",
                    "language": "en,fr",
                    "limit": 100,
                    "offset": offset,
                }
                if source.kind == "smartrecruiters_ma":
                    params["country"] = "ma"
                payload = fetch_json(client, endpoint, params)
                for row in rows(payload["content"]):
                    with isolate_row():
                        internship = (row.get("typeOfEmployment") or {}).get("id") == "intern"
                        if internship or INTERNSHIP.search(fold(row["name"])):
                            summaries[row["id"]] = row
                if offset + 100 >= payload["totalFound"]:
                    break
            else:
                raise ValueError("SmartRecruiters board exceeded the supported pagination limit")
        if len(summaries) > 150:
            raise ValueError("SmartRecruiters board returned too many internship postings")
        jobs = []
        for key, summary in summaries.items():
            if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", key):
                invalid_rows.set(invalid_rows.get() + 1)
                continue
            sleep(0.2)
            detail = fetch_json(client, f"{endpoint}/{key}", {})
            with isolate_row():
                if detail.get("active") is False:
                    continue
                sections = (detail.get("jobAd") or {}).get("sections") or {}
                content = "\n".join(
                    html_text((sections.get(name) or {}).get("text") or "")
                    for name in (
                        "jobDescription",
                        "qualifications",
                        "additionalInformation",
                    )
                )
                place = detail.get("location") or summary.get("location") or {}
                workplace = (
                    "remote"
                    if place.get("remote") is True
                    else (
                        "hybrid"
                        if place.get("hybrid") is True
                        else "onsite"
                        if place.get("remote") is False and place.get("hybrid") is False
                        else None
                    )
                )
                jobs.append(
                    Internship(
                        source=source,
                        external_id=key,
                        url=detail["postingUrl"],
                        title=detail["name"],
                        description=content[:40_000],
                        location=place.get("city") or None,
                        workplace=workplace,
                        published_at=detail.get("releasedDate"),
                        evidence={"listing_country": place["country"]}
                        if place.get("country")
                        else {},
                    )
                )
        return jobs


class AshbyAdapter:
    def discover(self, source: SourceSpec, client: httpx.Client) -> list[Internship]:
        payload = fetch_json(
            client,
            f"https://api.ashbyhq.com/posting-api/job-board/{source.key}",
            {},
        )
        jobs = []
        for job in rows(payload["jobs"]):
            with isolate_row():
                if job.get("isListed") is False:
                    continue
                jobs.append(
                    Internship(
                        source=source,
                        external_id=job["id"],
                        url=job["jobUrl"],
                        title=job["title"],
                        description=(job.get("descriptionPlain") or "")[:40_000],
                        location=(job.get("location") or "")[:300] or None,
                        workplace={"Remote": "remote", "Hybrid": "hybrid", "OnSite": "onsite"}.get(
                            job.get("workplaceType")
                        ),
                        published_at=job.get("publishedAt"),
                        evidence={"employment_type": job["employmentType"]}
                        if job.get("employmentType")
                        else {},
                    )
                )
        return jobs


ATS_ADAPTERS: dict[str, SourceAdapter] = {
    "greenhouse": GreenhouseAdapter(),
    "lever": LeverAdapter(),
    "lever_eu": LeverAdapter(),
    "smartrecruiters": SmartRecruitersAdapter(),
    "smartrecruiters_ma": SmartRecruitersAdapter(),
    "ashby": AshbyAdapter(),
}
