from __future__ import annotations

import os
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import AppSettings, store
from .db import Database
from .runner import run_pipeline

JOB_PREFIX = "pipeline-"


def start_scheduler(db: Database) -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
    if os.getenv("QINGLIU_DISABLE_SCHEDULER") == "1":
        scheduler.start()
        return scheduler
    apply_schedule(scheduler, db, store.settings, include_startup=True)
    scheduler.start()
    return scheduler


def reload_scheduler(scheduler: BackgroundScheduler, db: Database) -> None:
    if scheduler is None:
        return
    if os.getenv("QINGLIU_DISABLE_SCHEDULER") == "1":
        return
    apply_schedule(scheduler, db, store.settings, include_startup=False)


def apply_schedule(
    scheduler: BackgroundScheduler,
    db: Database,
    settings: AppSettings,
    *,
    include_startup: bool,
) -> None:
    for job in list(scheduler.get_jobs()):
        if job.id.startswith(JOB_PREFIX):
            scheduler.remove_job(job.id)
    if settings.scheduler.enabled:
        for time_value in settings.scheduler.times:
            hour, minute = _parse_time(time_value)
            scheduler.add_job(
                run_pipeline,
                CronTrigger(hour=hour, minute=minute, timezone="Asia/Shanghai"),
                args=[db],
                id=f"{JOB_PREFIX}daily-{hour:02d}-{minute:02d}",
                replace_existing=True,
                misfire_grace_time=3600,
            )
        if include_startup and settings.scheduler.run_on_startup:
            scheduler.add_job(
                run_pipeline,
                "date",
                run_date=datetime.now(scheduler.timezone),
                args=[db],
                id=f"{JOB_PREFIX}startup-run",
                replace_existing=True,
            )


def _parse_time(value: str) -> tuple[int, int]:
    try:
        hour, minute = (int(part) for part in value.split(":"))
        return hour % 24, minute % 60
    except Exception:
        return 8, 0
