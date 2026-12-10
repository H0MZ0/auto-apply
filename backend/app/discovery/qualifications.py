"""Conservative deterministic checks. Candidate equivalences require explicit owner evidence."""

import re

from app.discovery.eligibility import fold
from app.profile import Profile

CREDENTIAL = re.compile(
    r"\b(?:ph\.?d\.?|doctorat|master'?s?|bachelor'?s?|licence|bac\s*\+\s*[35]|degree|diplome|gpa|grade point average|graduation|currently enrolled|diplome|eligible to work|right to work|citizenship|permis de travail|work authori[sz]ation|autorisation de travail|fluent|courant|bilingue|[abc][12])\b|\b(?:\d+|one|two|three|four|five|cinq)\+?\s*(?:years?|ans?|annees?)\b"
)
PREFERRED = re.compile(r"\b(?:preferred|nice to have|optional|souhaite|atout|idealement)\b")


def qualifications(description: str, profile: Profile) -> tuple[list[str], list[str], list[str]]:
    verified = {
        fold(fact.value.strip().rstrip(".!?")): fold(fact.details.strip())
        for fact in profile.facts
        if fact.verified and fact.kind == "screening_answer"
    }
    met, unknown, failed = [], [], []
    for sentence in re.split(r"[.!?;,\n]+(?=\s|$)|\b(?:but|mais)\b", description):
        sentence = sentence.strip()
        text = fold(sentence)
        if not (
            CREDENTIAL.search(text)
            or re.search(r"\b(?:must|required|mandatory|obligatoire|exige|requis)\b", text)
        ) or (
            PREFERRED.search(text)
            and not re.search(r"mandatory|required|must|exige|obligatoire|requis", text)
        ):
            continue
        answer = verified.get(text)
        if answer in {"yes", "oui"}:
            met.append(sentence)
        elif answer in {"no", "non"}:
            failed.append(sentence)
        else:
            unknown.append(sentence)
    return met, unknown, failed
