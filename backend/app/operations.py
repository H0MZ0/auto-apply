from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db import Base, get_engine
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
    return {
        "worker_healthy": worker_healthy(session),
        "last_backup_at": latest.created_at if latest else None,
    }


if __name__ == "__main__":
    with Session(get_engine()) as connection:
        raise SystemExit(0 if worker_healthy(connection) else 1)
