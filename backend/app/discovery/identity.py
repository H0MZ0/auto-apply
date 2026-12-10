"""Version-one identity normalization shared with the historical-record migration."""

import re
from urllib.parse import urlsplit


def vacancy_identity(
    url: str, kind: str = "", board: str = "", external_id: str = ""
) -> str | None:
    parts = urlsplit(url)
    path = parts.path.strip("/").split("/")
    host = parts.hostname
    if (
        host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}
        and len(path) == 3
        and path[1] == "jobs"
        and path[2].isdigit()
    ):
        kind, board, external_id = "greenhouse", path[0], path[2]
    elif (
        host in {"jobs.lever.co", "jobs.eu.lever.co"}
        and len(path) in (2, 3)
        and (len(path) == 2 or path[2] == "apply")
    ):
        kind, board, external_id = (
            "lever_eu" if host == "jobs.eu.lever.co" else "lever",
            path[0],
            path[1],
        )
    elif (
        host == "jobs.ashbyhq.com"
        and len(path) in (2, 3)
        and (len(path) == 2 or path[2] == "application")
    ):
        kind, board, external_id = "ashby", path[0], path[1]
    elif host == "jobs.smartrecruiters.com" and len(path) == 2:
        kind, board, external_id = "smartrecruiters", path[0], path[1].split("-", 1)[0]
    elif kind not in {
        "greenhouse",
        "lever",
        "lever_eu",
        "ashby",
        "smartrecruiters",
        "smartrecruiters_ma",
    }:
        return None
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", board) or not re.fullmatch(
        r"[a-zA-Z0-9_.-]{1,250}", external_id
    ):
        return None
    return f"{kind.removesuffix('_ma')}:{board.lower()}:{external_id}"
