import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.discovery.schema import Internship
from app.profile import Preferences

INTERNSHIP = re.compile(r"\b(?:intern(?:ship)?s?|stage|stagiaire|pfe|trainee|co[- ]op)\b")
TECHNICAL = re.compile(
    r"\b(?:software|logiciel|developer|developpe\w*|backend|front[- ]?end|full[- ]?stack|"
    r"devops|cloud|systems?|systemes?|python|java|informatique|mobile|"
    r"data|donnees|ai|ia|machine learning|automation|qa|sre|cybersecurity|networking|reseaux)\b"
)
SENIOR = re.compile(r"\b(?:senior|staff|principal|director|directeur|manager)\b")
FRAUD_RISK = re.compile(
    r"\b(?:application fee|pay to apply|frais de candidature|avance de frais)\b"
)
TRACKING_KEYS = {"fbclid", "gclid", "msclkid", "gh_src", "lever-source"}


def fold(value: str) -> str:
    return "".join(
        letter
        for letter in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(letter)
    )


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    params = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_KEYS and not key.lower().startswith("utm_")
    )
    netloc = parts.netloc.lower().removesuffix(":443")
    return urlunsplit(("https", netloc, parts.path.rstrip("/") or "/", urlencode(params), ""))


@dataclass
class Eligibility:
    rejected: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.rejected:
            return "excluded"
        return "review" if self.review else "eligible"


def canonical_city(value: str) -> str:
    city = fold(value).split(",", 1)[0].strip()
    return {
        "marrakesh": "marrakech",
        "ben guerir": "benguerir",
        "casablanca (ville)": "casablanca",
        "ben-guerir": "benguerir",
    }.get(city, city)


def internship_candidate(job: Internship) -> bool:
    return bool(INTERNSHIP.search(fold(job.title))) or job.evidence.get(
        "employment_type", ""
    ).casefold() in {
        "intern",
        "internship",
    }


def assess(job: Internship, preferences: Preferences, *, active: bool = True) -> Eligibility:
    result = Eligibility()
    title = fold(job.title)
    description = fold(job.description)
    company = fold(job.source.company)
    if company in {fold(value) for value in preferences.blacklist}:
        result.rejected.append("Company is in the owner blacklist")
    if "qarera" in f"{company} {job.source.key.lower()} {urlsplit(str(job.url)).hostname}":
        result.rejected.append("Excluded employer")
    if not active or (job.expires_at and job.expires_at <= datetime.now(UTC)):
        result.rejected.append("Listing expired or removed")
    if re.search(
        r"\b(?:electrical|mechanical|civil|chemical) engineering\b|genie (?:civil|electrique|mecanique)",
        title,
    ) and not re.search(r"software|logiciel|informatique", title):
        result.rejected.append("Role is outside the software internship domains")
    if not internship_candidate(job) or SENIOR.search(title):
        result.rejected.append("Title does not describe an internship")
    elif not (TECHNICAL.search(title) or re.search(r"\bIT\b", job.title)):
        if TECHNICAL.search(description):
            result.review.append("Confirm the internship is a technical role")
        else:
            result.rejected.append("Listing does not describe a technical role")
    if FRAUD_RISK.search(description):
        result.review.append("Check potential application fee")

    if preferences.paid_only:
        if job.paid is False:
            result.rejected.append("Unpaid internship")
        elif job.paid is None:
            result.review.append("Verify compensation")
    minimum = job.duration_months or job.duration_min
    maximum = job.duration_months or job.duration_max
    if maximum is not None and maximum < preferences.minimum_months:
        result.rejected.append("Internship is shorter than the required minimum")
    elif minimum is None or minimum < preferences.minimum_months:
        result.review.append("Verify internship duration")

    if job.workplace == "remote":
        if job.eligible_countries is None and not job.worldwide:
            result.review.append("Verify remote eligibility from the candidate’s country")
        elif (
            job.eligible_countries is not None and preferences.country not in job.eligible_countries
        ):
            result.rejected.append("Remote listing excludes the candidate’s country")
    elif job.workplace in {"onsite", "hybrid"}:
        if not job.location:
            result.review.append("Verify the workplace city")
        elif not any(
            canonical_city(city) == canonical_city(job.location)
            for city in preferences.onsite_cities
        ):
            result.rejected.append("Workplace city is outside the allowed list")
    else:
        result.review.append("Verify workplace and location")
    return result
