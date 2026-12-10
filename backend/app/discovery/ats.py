import json
from html import unescape
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.discovery.schema import Internship, SourceAdapter, SourceSpec


def fetch_json(client: httpx.Client, url: str, params: dict[str, str | int]) -> Any:
    with client.stream("GET", url, params=params, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes(chunk_size=64 * 1024):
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
        return [
            Internship(
                source=source,
                external_id=str(job["id"]),
                url=job["absolute_url"],
                title=job["title"],
                description=html_text(job.get("content") or "")[:40_000],
                location=((job.get("location") or {}).get("name") or "")[:300] or None,
            )
            for job in payload["jobs"]
        ]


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
            jobs.extend(self._normalize(source, job) for job in page)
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


ATS_ADAPTERS: dict[str, SourceAdapter] = {
    "greenhouse": GreenhouseAdapter(),
    "lever": LeverAdapter(),
    "lever_eu": LeverAdapter(),
}
