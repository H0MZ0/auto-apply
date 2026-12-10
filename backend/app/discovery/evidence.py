import re

from app.discovery.eligibility import fold
from app.discovery.schema import Internship

UNPAID = re.compile(
    r"\b(?:unpaid|not (?:an? )?paid|non remunere\w*|sans (?:gratification|remuneration|indemnite)|no (?:stipend|salary|pay))\b"
)
PAID = re.compile(
    r"\b(?:paid internships?|internship (?:is )?paid|stage remunere\w*|(?:monthly )?stipend (?:of|provided)|salary of|(?:gratification|indemnite|remuneration) (?:de |mensuelle de )?\d+(?:[.,]\d+)?|gratification de stage (?:de|est versee|prevue)|paid position|stipend is provided)\b"
)
CONDITIONAL = re.compile(
    r"\b(?:no guarantee of (?:pay|compensation)|compensation (?:is )?(?:conditional|subject to)|may be paid|stipend (?:may|subject to)|paid (?:if|subject to)|remuneration (?:possible|selon)|selon profil|gratification eventuelle)\b"
)
MONTHS = re.compile(
    r"(?<![\d.,])\b(\d{1,2})(?:\s*(?:[-–—]|to|a)\s*(\d{1,2}))?[\s-]*(?:months?|mois)\b"
)
NON_DURATION = re.compile(
    r"experience|anciennete|training before|prior to|probation|preavis|notice period"
)
MA_REMOTE = re.compile(
    r"\b(?:remote from morocco|teletravail depuis le maroc|remote\s*[-(:,]\s*morocco|teletravail\s*[-(:,]\s*maroc)\b"
)
US_ONLY = re.compile(
    r"\b(?:united states only|us[- ]only|(?:us|united states) citizens only|u\.?s\.? residents only|only (?:us|united states) residents|must (?:reside|be based|live) in (?:the )?(?:us\b|united states))"
)
RESTRICTION = re.compile(
    r"\b(?:not|except|exclude\w*|excluding|restriction\w*|restricted|only|must|residen\w*|authoriz\w*|visa|timezone|time zone|utc|gmt|sauf|hors|uniquement|seulement|fuseau|autorisation|emea|europe)\b"
)


def duration_evidence(text: str, structured: int | None) -> tuple[str, int | None, int | None, str]:
    bounds = set()
    quotes = []
    if structured:
        bounds.add((structured, structured))
    for sentence in re.split(r"(?<!\d)\.(?=\s|$)|[;!?\n]", text):
        if NON_DURATION.search(sentence):
            continue
        for match in MONTHS.finditer(sentence):
            if not (
                re.search(
                    r"\b(?:internship|stage|duree|duration|commitment|placement|at least|up to|au moins)\b",
                    sentence,
                )
                or sentence.strip(" .:") == match.group()
            ):
                continue
            low = int(match[1])
            high = int(match[2] or low)
            if not 1 <= low <= high <= 36:
                return "conflict", None, None, match.group()
            prefix = sentence[: match.start()].rstrip()
            lower_only = re.search(r"(?:minimum|minimale?|at least|au moins)(?: de| of)?$", prefix)
            upper_only = re.search(r"(?:maximum|maximale?|up to|jusqu.a)(?: de| of)?$", prefix)
            bounds.add((None if upper_only else low, None if lower_only else high))
            quotes.append(match.group())
    if len(bounds) > 1:
        return "conflict", None, None, "; ".join(quotes)
    if not bounds:
        return (
            (
                "flexible"
                if re.search(r"(?:duration|duree)\W+(?:is |est )?flexible", text)
                else "unknown"
            ),
            None,
            None,
            "",
        )
    low, high = bounds.pop()
    kind = (
        "exact"
        if low == high
        else "maximum"
        if low is None
        else "minimum"
        if high is None
        else "range"
    )
    return kind, low, high, "; ".join(quotes)


def derive_evidence(job: Internship) -> Internship:
    text = fold(job.title + "\n" + job.description)
    location = fold(job.location or "")
    evidence = dict(job.evidence)
    updates = {}

    def quote(key: str, phrase: str) -> None:
        if phrase and (key in evidence or len(evidence) < 19):
            evidence[key] = phrase[:200]

    negative = UNPAID.search(text)
    positive = PAID.search(UNPAID.sub(" ", text))
    yes = bool(positive or job.paid is True)
    no = bool(negative or job.paid is False)
    conditional = CONDITIONAL.search(text)
    pay = (
        "conflict"
        if yes and no
        else "conditional"
        if conditional
        else "paid"
        if yes
        else "unpaid"
        if no
        else "unknown"
    )
    updates.update(compensation=pay, paid={"paid": True, "unpaid": False}.get(pay))
    quote("paid", "; ".join(m.group() for m in (positive, negative, conditional) if m))
    amount = re.search(
        r"\b(?:salary|stipend|allowance|salaire|indemnite|remuneration|gratification)\s*(?:(?:monthly|mensuelle?|of|de|is|est)\s+|[:=]\s*){0,3}(?:(MAD|EUR|USD|GBP)\s*(\d+(?:[ .,]\d+)*)|(\d+(?:[ .,]\d+)*)\s*(MAD|EUR|USD|GBP|dirhams?|euros?))\b",
        job.description,
        re.I,
    )
    if amount:
        currency = (amount[1] or amount[4]).upper()
        updates["compensation_currency"] = (
            "MAD"
            if currency.startswith("DIRHAM")
            else "EUR"
            if currency.startswith("EURO")
            else currency
        )
        updates["compensation_amount"] = (amount[2] or amount[3])[:32]
        quote("compensation_amount", amount.group())
        if re.fullmatch(r"[0., ]+", updates["compensation_amount"]):
            updates.update(
                compensation="conflict" if yes else "unpaid", paid=None if yes else False
            )
    kind, low, high, phrase = duration_evidence(text, job.duration_months)
    updates.update(
        duration_kind=kind,
        duration_min=low,
        duration_max=high,
        duration_months=low if kind == "exact" else None,
    )
    quote("duration", phrase)
    geo = location + "\n" + text
    remote = MA_REMOTE.search(geo)
    world = re.search(r"\b(?:worldwide|remote anywhere in the world|anywhere in the world)\b", geo)
    us = US_ONLY.search(geo)
    if job.workplace is None and (remote or "remote" in location or "teletravail" in location):
        updates["workplace"] = "remote"
    if updates.get("workplace", job.workplace) == "remote":
        if us:
            updates["eligible_countries"] = ["US"]
            quote("eligible_countries", us.group())
        elif remote and not RESTRICTION.search(geo) and job.eligible_countries is None:
            updates["eligible_countries"] = ["MA"]
            quote("eligible_countries", remote.group())
        elif world and not RESTRICTION.search(geo) and job.eligible_countries is None:
            updates["worldwide"] = True
            quote("eligible_countries", world.group())
    return job.model_copy(update={**updates, "evidence": evidence})
