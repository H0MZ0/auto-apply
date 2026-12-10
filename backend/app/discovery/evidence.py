import re

from app.discovery.eligibility import fold
from app.discovery.schema import Internship

PAID = re.compile(
    r"\b(?:paid internship|internship (?:is )?paid|stage remunere|gratification de stage)\b"
)
UNPAID = re.compile(r"\b(?:unpaid|not (?:an? )?paid|non remunere|sans gratification)\b")
DURATION = (
    re.compile(r"\b(?:duration|duree)\s*(?:is|of|de|:|-)?\s*(\d{1,2})\s*(?:months?|mois)\b"),
    re.compile(r"(?<![\d.,])(\d{1,2})\s*[- ]\s*month\s+internship\b"),
    re.compile(r"\bstage de (\d{1,2})\s*mois\b"),
)
MA_REMOTE_LABEL = re.compile(r"^(?:remote|teletravail)\s*[-–(,: ]+\s*(?:morocco|maroc)\)?$")
MA_REMOTE_TEXT = re.compile(r"\b(?:remote from morocco|teletravail depuis le maroc)\b")


def derive_evidence(job: Internship) -> Internship:
    text = fold(job.description)
    location = fold(job.location or "")
    updates = {}
    evidence = dict(job.evidence)

    def store(field: str, value, match: str) -> None:
        if len(evidence) < 19:
            updates[field] = value
            evidence[field] = match[:200]

    if job.paid is None:
        paid = PAID.search(text)
        unpaid = UNPAID.search(text)
        if unpaid and not paid:
            store("paid", False, unpaid.group())
        elif paid and not unpaid:
            store("paid", True, paid.group())

    if job.duration_months is None:
        matches = {
            int(match[1]): match.group() for pattern in DURATION for match in pattern.finditer(text)
        }
        if len(matches) == 1:
            months, phrase = next(iter(matches.items()))
            if 1 <= months <= 36:
                store("duration_months", months, phrase)

    exact_remote = MA_REMOTE_LABEL.fullmatch(location)
    text_remote = MA_REMOTE_TEXT.search(text)
    explicit_remote = text_remote and not re.search(
        r"\b(?:not|except|excluding|seulement|sauf|hors|onsite|on-site|hybrid|hybride)\b", text
    )
    if job.workplace is None and (
        location in {"remote", "teletravail"} or exact_remote or explicit_remote
    ):
        store(
            "workplace",
            "remote",
            (text_remote.group() if explicit_remote else job.location) or location,
        )
    if job.eligible_countries is None and (
        job.workplace == "remote" or updates.get("workplace") == "remote"
    ):
        if exact_remote or explicit_remote:
            store("eligible_countries", ["MA"], (exact_remote or text_remote).group())

    return job.model_copy(update={**updates, "evidence": evidence}) if updates else job
