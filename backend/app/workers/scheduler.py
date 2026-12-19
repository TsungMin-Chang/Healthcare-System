"""Scheduled jobs (APScheduler), one process.

| Job              | When                         | Requirement |
| ---------------- | ---------------------------- | ----------- |
| tdx_fetch        | only with TDX_SCHEDULED=true | RT-001      |
| daily_backup     | daily at BACKUP_HOUR:00      | DM-009      |
| slot_generation  | daily 01:00                  | GFR-001     |
| integrity_check  | daily 03:00                  | DM-010      |
| unsigned_records | hourly                       | DM-005      |

Times are in `APP_TIMEZONE`. Run: `python -m app.workers scheduler`
(compose service `scheduler`, profile `workers`). TDX is normally fetched on demand by the backend
(app/workers/jobs/tdx_fetch.py), so it is not scheduled unless TDX_SCHEDULED=true; `python -m app.workers
traffic` runs only tdx_fetch on a timer and should not be used with a free TDX key.
"""

import logging
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import Settings, get_settings
from app.workers.jobs import backup, integrity_check, slot_generation, tdx_fetch, unsigned_records

log = logging.getLogger(__name__)


def build_scheduler(settings: Settings, *, slots_only: bool = False, traffic_only: bool = False) -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=settings.tz)
    common = {"args": [settings], "max_instances": 1, "coalesce": True}
    if traffic_only:   # RT-001 only; the first fetch runs right away
        scheduler.add_job(tdx_fetch.run, IntervalTrigger(minutes=settings.tdx_fetch_interval_minutes), id="tdx_fetch",
                          next_run_time=datetime.now(settings.tz), **common)
        return scheduler
    scheduler.add_job(slot_generation.run, CronTrigger(hour=1, minute=0, timezone=settings.tz), id="slot_generation", **common)
    if slots_only:
        return scheduler
    if settings.tdx_scheduled:
        scheduler.add_job(tdx_fetch.run, IntervalTrigger(minutes=settings.tdx_fetch_interval_minutes), id="tdx_fetch", **common)
    scheduler.add_job(backup.run, CronTrigger(hour=settings.backup_hour, minute=0), id="daily_backup", **common)
    scheduler.add_job(integrity_check.run, CronTrigger(hour=3, minute=0), id="integrity_check", **common)
    scheduler.add_job(unsigned_records.run, IntervalTrigger(hours=1), id="unsigned_records", **common)
    return scheduler


def main(*, slots_only: bool = False, traffic_only: bool = False) -> None:
    settings = get_settings()
    scheduler = build_scheduler(settings, slots_only=slots_only, traffic_only=traffic_only)
    for job in scheduler.get_jobs():
        log.info("scheduled %s: %s", job.id, job.trigger)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass
