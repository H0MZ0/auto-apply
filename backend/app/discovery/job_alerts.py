"""Recognize vacancy links carried by job alerts without fetching their destinations."""

import re
from urllib.parse import parse_qs, urlsplit


def platform_vacancy(url: str) -> tuple[str, str] | None:
    try:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or parts.username
            or parts.password
            or parts.port not in {None, 443}
        ):
            return None
    except ValueError:
        return None

    host = parts.hostname or ""
    if re.fullmatch(r"(?:[a-z]{2,3}\.)?linkedin\.com", host):
        match = re.fullmatch(r"/(?:comm/)?jobs/view/(?:[^/]{1,200}-)?([0-9]{5,20})/?", parts.path)
        if match:
            return "LinkedIn", f"https://www.linkedin.com/jobs/view/{match[1]}/"

    if re.fullmatch(r"(?:[a-z]{2,3}\.)?indeed\.(?:com|fr|co\.uk)", host):
        if parts.path in {"/viewjob", "/rc/clk", "/pagead/clk"}:
            keys = parse_qs(parts.query).get("jk", [])
            if len(keys) == 1 and re.fullmatch(r"[A-Fa-f0-9]{16}", keys[0]):
                return "Indeed", f"https://{host}/viewjob?jk={keys[0].lower()}"

    if host in {"stagiaires.ma", "www.stagiaires.ma"}:
        match = re.fullmatch(
            r"/stage-emploi-maroc/([0-9]{1,12})(?:-[a-zA-Z0-9-]{1,220})?/?", parts.path
        )
        if match:
            return "Stagiaires.ma", f"https://www.stagiaires.ma{parts.path.rstrip('/')}"
    return None
