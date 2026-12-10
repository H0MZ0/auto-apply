import logging
import os
import signal
from datetime import UTC, datetime
from threading import Event
from zoneinfo import ZoneInfo

import httpx
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.discovery.service import enabled_sources, scan_source
from app.operations import WorkerHeartbeat, record

logger = logging.getLogger(__name__)
SCHEDULER_LOCK = 607_014_275
JOB_ID = "discovery"


def discover() -> None:
    with Session(get_engine()) as session:
        sources = enabled_sources(session)
    for kind, key in sources:
        try:
            with Session(get_engine()) as session:
                count = scan_source(session, kind, key)
            if count is not None:
                logger.info("Source %s/%s observed %d postings", kind, key, count)
                with Session(get_engine()) as session:
                    record(
                        session, "discovery", f"Scanned {kind}/{key}. Observed {count} postings."
                    )
                    session.commit()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("Discovery failed for %s/%s", kind, key)
            with Session(get_engine()) as session:
                record(session, "discovery", f"Discovery failed for {kind}/{key}", level="error")
                session.commit()


def configure_schedule(scheduler: BackgroundScheduler, minutes: int) -> None:
    job = scheduler.get_job(JOB_ID)
    trigger = IntervalTrigger(minutes=minutes, timezone=scheduler.timezone)
    if job is None:
        scheduler.add_job(
            "app.worker:discover",
            trigger,
            id=JOB_ID,
            next_run_time=datetime.now(UTC),
            coalesce=True,
            misfire_grace_time=24 * 60 * 60,
            max_instances=1,
        )
    elif job.trigger.interval != trigger.interval:
        scheduler.reschedule_job(JOB_ID, trigger=trigger)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    minutes = int(os.getenv("DISCOVERY_INTERVAL_MINUTES", "30"))
    if minutes < 30:
        raise ValueError("DISCOVERY_INTERVAL_MINUTES must be at least 30")
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    engine = get_engine()
    with engine.connect() as lease:
        if not lease.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": SCHEDULER_LOCK}):
            raise RuntimeError("Another scheduler owns the PostgreSQL lease")
        lease.commit()
        scheduler = BackgroundScheduler(
            jobstores={"default": SQLAlchemyJobStore(engine=engine)},
            timezone=ZoneInfo(os.getenv("TZ", "Africa/Casablanca")),
        )
        scheduler.start(paused=True)
        try:
            configure_schedule(scheduler, minutes)
            if scheduler.get_job("applications") is None:
                scheduler.add_job(
                    "app.applications.delivery:process_applications",
                    "interval",
                    minutes=5,
                    id="applications",
                    coalesce=True,
                    max_instances=1,
                )
            if scheduler.get_job("gmail") is None:
                scheduler.add_job(
                    "app.inbox:scheduled_sync",
                    "interval",
                    minutes=15,
                    id="gmail",
                    coalesce=True,
                    max_instances=1,
                )
            if scheduler.get_job("telegram") is None:
                scheduler.add_job(
                    "app.notifications:deliver",
                    "interval",
                    minutes=5,
                    id="telegram",
                    coalesce=True,
                    max_instances=1,
                )
            if scheduler.get_job("backup") is None:
                scheduler.add_job(
                    "app.backup:scheduled_backup",
                    "cron",
                    hour=3,
                    minute=15,
                    id="backup",
                    coalesce=True,
                    max_instances=1,
                    misfire_grace_time=86400,
                )
            if scheduler.get_job("followups") is None:
                scheduler.add_job(
                    "app.followups:scheduled_followups",
                    "interval",
                    minutes=60,
                    id="followups",
                    coalesce=True,
                    max_instances=1,
                )
            if scheduler.get_job("daily") is None:
                scheduler.add_job(
                    "app.followups:daily_summary",
                    "cron",
                    hour=18,
                    minute=0,
                    id="daily",
                    coalesce=True,
                    max_instances=1,
                )
            scheduler.resume()
            while not stop.is_set():
                heartbeat = {"checked_at": datetime.now(UTC)}
                lease.execute(
                    insert(WorkerHeartbeat)
                    .values(id=1, **heartbeat)
                    .on_conflict_do_update(
                        index_elements=[WorkerHeartbeat.id],
                        set_=heartbeat,
                    )
                )
                lease.commit()
                if stop.wait(20):
                    break
        finally:
            scheduler.shutdown(wait=True)
            if not lease.invalidated:
                lease.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": SCHEDULER_LOCK})
                lease.commit()


if __name__ == "__main__":
    main()
