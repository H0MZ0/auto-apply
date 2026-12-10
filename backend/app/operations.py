from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import JSON, DateTime, String, Text, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db import Base, get_engine, job_table
from app.profile import Database

router = APIRouter(prefix="/api/system", tags=["system"])


class SystemEvent(Base):
    __tablename__ = "system_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(50))
    level: Mapped[str] = mapped_column(String(15))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    level: str
    detail: str
    created_at: datetime


def record(session: Session, category: str, detail: str, *, level: str = "info") -> None:
    session.add(SystemEvent(category=category, level=level, detail=detail))


@router.get("/logs")
def logs(session: Database, limit: Annotated[int, Query(ge=1, le=200)] = 60) -> list[EventView]:
    rows = session.scalars(select(SystemEvent).order_by(SystemEvent.id.desc()).limit(limit))
    return [EventView.model_validate(event) for event in rows]


class JobHealth(Base):
    __tablename__ = "job_health"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    status: Mapped[str] = mapped_column(String(24))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metrics: Mapped[dict | None] = mapped_column(JSON)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def worker_healthy(session: Session) -> bool:
    entry = session.get(WorkerHeartbeat, 1)
    return bool(entry and datetime.now(UTC) - entry.checked_at < timedelta(seconds=100))


@router.get("/status")
def system_status(session: Database) -> dict:
    latest = session.scalar(
        select(SystemEvent)
        .where(
            SystemEvent.category == "backup",
            SystemEvent.level == "info",
        )
        .order_by(SystemEvent.id.desc())
        .limit(1)
    )
    schedule = dict(session.execute(select(job_table.c.id, job_table.c.next_run_time)).all())
    return {
        "worker_healthy": worker_healthy(session),
        "last_backup_at": latest.created_at if latest else None,
        "backup_overdue": not latest or datetime.now(UTC) - latest.created_at > timedelta(hours=30),
        "offhost_copy_at": session.scalar(
            select(func.max(SystemEvent.created_at)).where(
                SystemEvent.category == "backup_copy", SystemEvent.level == "info"
            )
        ),
        "jobs": [
            dict(
                name=j.name,
                status=j.status,
                finished_at=j.finished_at,
                last_success_at=j.last_success_at,
                started_at=j.started_at,
                duration_seconds=(j.finished_at - j.started_at).total_seconds()
                if j.finished_at and j.started_at
                else None,
                next_at=datetime.fromtimestamp(schedule[j.name], UTC)
                if schedule.get(j.name)
                else None,
                metrics=j.metrics,
            )
            for j in session.scalars(select(JobHealth).order_by(JobHealth.name))
        ],
    }


@router.get("/ai")
def ai_status(session: Database) -> dict:
    from zoneinfo import ZoneInfo

    from app.ai.models import AIHealth, AIUsage
    from app.ai.providers import providers
    from app.ai.service import limit_for

    day = datetime.now(ZoneInfo("Africa/Casablanca")).date()
    counts = {
        row.provider: row.requests
        for row in session.scalars(select(AIUsage).where(AIUsage.day == day))
    }
    health = {row.provider: row for row in session.scalars(select(AIHealth))}
    configured = {provider.name: provider.model for provider in providers(session)}
    return {
        "day": day,
        "requests": counts.get("total", 0),
        "daily_limit": limit_for("AI_DAILY_REQUEST_LIMIT", 25, 1000),
        "input_limit": limit_for("AI_INPUT_TOKEN_LIMIT", 8192, 32000),
        "output_limit": limit_for("AI_OUTPUT_TOKEN_LIMIT", 400, 2000),
        "providers": [
            {
                "name": name,
                "model": configured.get(name),
                "status": (health[name].status if name in health else "ready")
                if name in configured
                else "disabled",
                "requests": counts.get(name, 0),
                "checked_at": health[name].checked_at if name in health else None,
            }
            for name in ("chatgpt", "openrouter", "gemini", "local")
        ],
    }


if __name__ == "__main__":
    with Session(get_engine()) as connection:
        raise SystemExit(0 if worker_healthy(connection) else 1)


def trim_diagnostics() -> dict:
    """Retain application, authorization, backup and security evidence independently of transient diagnostics."""
    from app.ai.models import AICache

    cutoff = datetime.now(UTC) - timedelta(days=90)
    with Session(get_engine()) as session:
        caches = (
            select(AICache.key)
            .where(AICache.created_at < cutoff)
            .order_by(AICache.created_at)
            .limit(500)
        )
        logs = (
            select(SystemEvent.id)
            .where(
                SystemEvent.created_at < cutoff,
                SystemEvent.category.in_(["discovery", "scheduler"]),
                SystemEvent.level == "info",
            )
            .order_by(SystemEvent.id)
            .limit(500)
        )
        cache_count = session.execute(delete(AICache).where(AICache.key.in_(caches))).rowcount
        log_count = session.execute(delete(SystemEvent).where(SystemEvent.id.in_(logs))).rowcount
        session.commit()
        return {"expired_cache_entries": cache_count, "expired_diagnostics": log_count}
