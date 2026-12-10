from datetime import UTC, datetime, timedelta

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler

from app.worker import JOB_ID, configure_schedule


def test_restart_preserves_existing_next_run(tmp_path):
    url = f"sqlite:///{tmp_path / 'jobs.db'}"
    old = BackgroundScheduler(jobstores={"default": SQLAlchemyJobStore(url=url)})
    old.start(paused=True)
    try:
        configure_schedule(old, 30)
        old.modify_job(JOB_ID, next_run_time=datetime.now(UTC) + timedelta(minutes=10))
        next_run = old.get_job(JOB_ID).next_run_time
    finally:
        old.shutdown()
    new = BackgroundScheduler(jobstores={"default": SQLAlchemyJobStore(url=url)})
    new.start(paused=True)
    try:
        configure_schedule(new, 30)
        assert new.get_job(JOB_ID).next_run_time == next_run
        configure_schedule(new, 60)
        assert new.get_job(JOB_ID).trigger.interval.total_seconds() == 3600
    finally:
        new.shutdown()
