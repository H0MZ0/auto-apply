import json
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_hex
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.models import AICache, AIClaim, AIHealth, AIUsage
from app.ai.providers import ProviderUnavailable, providers, validate_payload


def limit_for(name: str, default: int, maximum: int) -> int:
    try:
        return min(maximum, max(0, int(os.getenv(name, str(default)))))
    except ValueError:
        return 0


def reserve_request(session: Session, provider: str, limit: int) -> bool:
    day = datetime.now(ZoneInfo("Africa/Casablanca")).date()
    statement = insert(AIUsage).values(day=day, provider="total", requests=1)
    current = session.scalar(
        statement.on_conflict_do_update(
            index_elements=[AIUsage.day, AIUsage.provider],
            set_={"requests": AIUsage.requests + 1},
            where=AIUsage.requests < limit,
        ).returning(AIUsage.requests)
    )
    if current is None:
        session.rollback()
        return False
    session.execute(
        insert(AIUsage)
        .values(day=day, provider=provider, requests=1)
        .on_conflict_do_update(
            index_elements=[AIUsage.day, AIUsage.provider],
            set_={"requests": AIUsage.requests + 1},
        )
    )
    session.commit()
    return True


def record_health(session: Session, provider: str, status: str) -> None:
    now = datetime.now(UTC)
    cooldowns = {"quota": timedelta(minutes=30), "unavailable": timedelta(minutes=5)}
    retry_at = now + cooldowns[status] if status in cooldowns else None
    values = {"status": status, "checked_at": now, "retry_at": retry_at}
    session.execute(
        insert(AIHealth)
        .values(provider=provider, **values)
        .on_conflict_do_update(
            index_elements=[AIHealth.provider],
            set_=values,
        )
    )


def claim_request(session: Session, key: str, owner: str) -> bool:
    now = datetime.now(UTC)
    values = {"owner": owner, "expires_at": now + timedelta(minutes=3)}
    stmt = insert(AIClaim).values(key=key, **values)
    return (
        session.scalar(
            stmt.on_conflict_do_update(
                index_elements=[AIClaim.key],
                set_=values,
                where=AIClaim.expires_at <= now,
            ).returning(AIClaim.key)
        )
        is not None
    )


def release_claim(session: Session, key: str, owner: str) -> None:
    session.execute(delete(AIClaim).where(AIClaim.key == key, AIClaim.owner == owner))


def infer(
    session: Session,
    *,
    instructions: str,
    data: dict,
    schema: dict,
    validate: Callable[[dict], dict],
    background: bool = False,
) -> dict | None:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False)
    schema_text = json.dumps(schema, sort_keys=True)
    input_limit = limit_for("AI_INPUT_TOKEN_LIMIT", 8192, 32000)
    output_limit = limit_for("AI_OUTPUT_TOKEN_LIMIT", 400, 2000)
    daily_limit = limit_for("AI_DAILY_REQUEST_LIMIT", 25, 1000)
    # UTF-8 bytes plus framing overhead is a conservative bound for the supported text tokenizers.
    if len((raw + instructions + schema_text).encode()) + 128 > input_limit or not output_limit:
        return None
    with httpx.Client(timeout=25, trust_env=False, follow_redirects=False) as client:
        for provider in providers(session, background=background):
            identity = json.dumps(
                [provider.name, provider.model, instructions, raw, schema_text, output_limit]
            )
            key = sha256(identity.encode()).hexdigest()
            if cached := session.get(AICache, key):
                try:
                    return validate(cached.response)
                except ValueError:
                    session.delete(cached)
                    session.commit()
            health = session.get(AIHealth, provider.name)
            if health and health.retry_at and health.retry_at > datetime.now(UTC):
                continue
            if not daily_limit:
                continue
            owner = token_hex(16)
            if not claim_request(session, key, owner):
                session.rollback()
                return None
            # Another worker may have populated the cache while this request acquired its lease.
            if cached := session.get(AICache, key, populate_existing=True):
                try:
                    result = validate(cached.response)
                except ValueError:
                    session.delete(cached)
                else:
                    release_claim(session, key, owner)
                    session.commit()
                    return result
            if not reserve_request(session, provider.name, daily_limit):
                continue
            try:
                raw_result = provider.infer(client, instructions, raw, schema, output_limit)
                result = validate(validate_payload(raw_result))
            except httpx.HTTPStatusError as exc:
                record_health(
                    session,
                    provider.name,
                    "quota" if exc.response.status_code == 429 else "unavailable",
                )
            except (
                httpx.HTTPError,
                ProviderUnavailable,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
            ):
                record_health(session, provider.name, "unavailable")
            else:
                session.execute(
                    insert(AICache).values(key=key, response=result).on_conflict_do_nothing()
                )
                record_health(session, provider.name, "healthy")
                release_claim(session, key, owner)
                session.commit()
                return result
            release_claim(session, key, owner)
            session.commit()
    return None
