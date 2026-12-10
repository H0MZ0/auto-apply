import re

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.discovery.eligibility import fold

ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
INSTRUCTION = re.compile(
    r"\b(?:send|submit|email|envoyez|envoyer|adressez|transmettre|postulez)\b.{0,65}\b(?:resume|cv|application|candidature)\b.{0,45}$",
    re.I,
)
NEGATION = re.compile(r"\b(?:not|never|no|pas|aucun|ne|example|exemple|avoid|sauf)\b")


def resolve_destination(description: str, domain: str | None) -> tuple[str | None, str]:
    if not domain:
        return None, "Verify the official employer email domain in Sources."
    addresses = {}
    for match in ADDRESS.finditer(description):
        start = max(
            description.rfind("\n", 0, match.start()), description.rfind(". ", 0, match.start())
        )
        context = description[max(start + 1, match.start() - 160) : match.start()]
        address = match.group().lower()
        if not INSTRUCTION.search(fold(context)) or NEGATION.search(fold(context)):
            continue
        end = re.search(r"(?:\n|[.!?]\s|$)", description[match.end() :])
        instruction = description[start + 1 : match.end() + end.start()]
        if len({other.lower() for other in ADDRESS.findall(instruction)}) != 1:
            return None, "Multiple published addresses in one instruction. Confirm the recipient."
        local, host = address.split("@")
        if host != domain.casefold() or re.search(r"no[._-]?reply|notification|donotreply", local):
            return (
                None,
                "Recruitment address is a third-party or notification mailbox. Verify the employer destination.",
            )
        try:
            TypeAdapter(EmailStr).validate_python(address)
        except ValidationError:
            continue
        addresses[address] = (context + match.group()).strip()
    if len(addresses) != 1:
        return (
            None,
            "Confirm a single published address explicitly accepting applications for this role.",
        )
    return next(iter(addresses.items()))
