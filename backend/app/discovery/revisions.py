import hashlib
import json

from app.discovery.schema import Internship


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def material_digest(job: Internship) -> str:
    fields = job.model_dump(mode="json", exclude_none=True)
    for key in ("title", "description", "location"):
        if key in fields:
            fields[key] = " ".join(fields[key].split())
    if job.eligible_countries is not None:
        fields["eligible_countries"] = sorted(set(job.eligible_countries))
    return digest(fields)
