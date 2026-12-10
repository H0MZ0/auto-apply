"""Conservative deterministic checks. Candidate equivalences require explicit owner evidence."""

import re

from app.discovery.eligibility import fold
from app.profile import Profile

CREDENTIAL = re.compile(
    r"\b(?:ph\.?d\.?|doctorat|master'?s?|bachelor'?s?|licence|bac\s*\+\s*[35]|degree|diplome|work authori[sz]ation|autorisation de travail|fluent|courant|bilingue|[abc][12])\b|\b(?:\d+|one|two|three|four|five|cinq)\+?\s*(?:years?|ans?|annees?)\b"
)
PREFERRED = re.compile(r"\b(?:preferred|nice to have|optional|souhaite|atout|idealement)\b")


def qualifications(description: str, profile: Profile) -> tuple[list[str], list[str]]:
    verified = {
        fold(fact.value.strip())
        for fact in profile.facts
        if fact.verified and fact.kind == "screening_answer"
    }
    met, unknown = [], []
    for sentence in re.split(r"[.!?;\n]+(?=\s|$)", description):
        sentence = sentence.strip()
        text = fold(sentence)
        if not CREDENTIAL.search(text) or PREFERRED.search(text):
            continue
        (met if text in verified else unknown).append(sentence)
    return met, unknown
