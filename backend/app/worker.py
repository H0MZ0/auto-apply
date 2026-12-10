import logging
import os
import signal
from datetime import UTC, datetime
from threading import Event
from zoneinfo import ZoneInfo

import httpx
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, EVENT_JOB_MISSED
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.util import ref_to_obj
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.discovery.service import enabled_sources, scan_source
from app.operations import JobHealth, WorkerHeartbeat, record

logger = logging.getLogger(__name__)
SCHEDULER_LOCK = 607_014_275
JOB_ID = "discovery"


def discover() -> dict:
    observed = failures = skipped = 0
    with Session(get_engine()) as session:
        sources = enabled_sources(session)
    for kind, key in sources:
        try:
            with Session(get_engine()) as session:
                count = scan_source(session, kind, key)
            if count is None:
                skipped += 1
            else:
                observed += count
                logger.info("Source %s/%s observed %d postings", kind, key, count)
                with Session(get_engine()) as session:
                    record(
                        session, "discovery", f"Scanned {kind}/{key}. Observed {count} postings."
                    )
                    session.commit()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            failures += 1
            logger.warning("Discovery failed for %s/%s", kind, key)
            with Session(get_engine()) as session:
                record(session, "discovery", f"Discovery failed for {kind}/{key}", level="error")
                session.commit()

    return {
        "sources": len(sources),
        "postings": observed,
        "failed": failures,
        "skipped": skipped,
        "note": "Configure an approved board" if not sources else "",
    }


def observed_job(job_id: str, callback: str):
    with Session(get_engine()) as session:
        values = {
            "status": "running",
            "started_at": datetime.now(UTC),
            "finished_at": None,
            "metrics": None,
        }
        session.execute(
            insert(JobHealth)
            .values(name=job_id, **values)
            .on_conflict_do_update(index_elements=[JobHealth.name], set_=values)
        )
        session.commit()
    return ref_to_obj(callback)()


def register(
    scheduler: BackgroundScheduler,
    job_id: str,
    callback: str,
    trigger: IntervalTrigger | CronTrigger,
    *,
    immediate: bool = False,
) -> None:
    job = scheduler.get_job(job_id)
    if job is None:
        start = {"next_run_time": datetime.now(UTC)} if immediate else {}
        scheduler.add_job(
            "app.worker:observed_job",
            trigger,
            args=(job_id, callback),
            id=job_id,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=86400,
            **start,
        )
    elif str(job.trigger) != str(trigger) or job.trigger.timezone != trigger.timezone:
        scheduler.reschedule_job(job_id, trigger=trigger)
    if job and (job.func_ref != "app.worker:observed_job" or job.args != (job_id, callback)):
        scheduler.modify_job(job_id, func="app.worker:observed_job", args=(job_id, callback))


def configure_schedule(scheduler: BackgroundScheduler, minutes: int) -> None:
    trigger = IntervalTrigger(minutes=minutes, timezone=scheduler.timezone)
    register(scheduler, JOB_ID, "app.worker:discover", trigger, immediate=True)


def configure_periodic(scheduler: BackgroundScheduler) -> None:
    intervals = (
        ("feeds", "app.discovery.leads:poll_feeds", "FEED_INTERVAL_MINUTES", 360),
        (
            "preparation",
            "app.applications.preparation:prepare_recent",
            "PREPARATION_INTERVAL_MINUTES",
            5,
        ),
        (
            "applications",
            "app.applications.delivery:process_applications",
            "APPLICATION_INTERVAL_MINUTES",
            5,
        ),
        ("gmail", "app.inbox:scheduled_sync", "GMAIL_SYNC_INTERVAL_MINUTES", 15),
        ("telegram", "app.notifications:deliver", "TELEGRAM_INTERVAL_MINUTES", 5),
        ("followups", "app.followups:scheduled_followups", "FOLLOWUP_INTERVAL_MINUTES", 60),
        ("analysis", "app.discovery.matching:analyze_recent", "AI_ANALYSIS_INTERVAL_MINUTES", 30),
    )
    for job_id, callback, variable, default in intervals:
        minutes = max(5, int(os.getenv(variable, str(default))))
        register(
            scheduler,
            job_id,
            callback,
            IntervalTrigger(minutes=minutes, timezone=scheduler.timezone),
        )
    for job_id, callback, variable, default in (
        ("retention", "app.operations:trim_diagnostics", "RETENTION_TIME", "04:15"),
        ("backup", "app.backup:scheduled_backup", "BACKUP_TIME", "03:15"),
        ("daily", "app.followups:daily_summary", "DAILY_SUMMARY_TIME", "18:00"),
    ):
        hour, minute = map(int, os.getenv(variable, default).split(":"))
        register(
            scheduler,
            job_id,
            callback,
            CronTrigger(hour=hour, minute=minute, timezone=scheduler.timezone),
        )


def record_job_health(event) -> None:
    state = {EVENT_JOB_ERROR: "failed", EVENT_JOB_EXECUTED: "ran", EVENT_JOB_MISSED: "missed"}[
        event.code
    ]
    now = datetime.now(UTC)
    values = {"status": state, "finished_at": now}
    if state == "ran":
        result = getattr(event, "retval", None)
        if isinstance(result, dict):
            values["metrics"] = result
        if isinstance(result, dict) and result.get("failed"):
            values["status"] = "degraded"
        else:
            values["last_success_at"] = now
    with Session(get_engine()) as session:
        session.execute(
            insert(JobHealth)
            .values(name=event.job_id, **values)
            .on_conflict_do_update(index_elements=[JobHealth.name], set_=values)
        )
        if state != "ran":
            record(
                session,
                "scheduler",
                f"{event.job_id} {state}. Check the worker and integration status.",
                level="error",
            )
        session.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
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
        scheduler.add_listener(
            record_job_health, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED
        )
        scheduler.start(paused=True)
        try:
            configure_schedule(scheduler, minutes)
            configure_periodic(scheduler)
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
