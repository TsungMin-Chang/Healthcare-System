"""Scheduled jobs (APScheduler), one process.

| Job              | When                         | Requirement |
| ---------------- | ---------------------------- | ----------- |
| tdx_fetch        | every TDX_FETCH_INTERVAL min | RT-001      |
| daily_backup     | daily at BACKUP_HOUR:00      | DM-009      |
| slot_generation  | daily 01:00                  | GFR-001     |
| integrity_check  | daily 03:00                  | DM-010      |
| unsigned_records | hourly                       | DM-005      |

Times are in `APP_TIMEZONE`. Run: `python -m app.workers scheduler`
(compose service `scheduler`, profile `workers`).
"""

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import Settings, get_settings
from app.workers.jobs import backup, integrity_check, slot_generation, tdx_fetch, unsigned_records

log = logging.getLogger(__name__)


def build_scheduler(settings: Settings, *, slots_only: bool = False) -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=settings.tz)
    common = {"args": [settings], "max_instances": 1, "coalesce": True}
    scheduler.add_job(slot_generation.run, CronTrigger(hour=1, minute=0, timezone=settings.tz), id="slot_generation", **common)
    if slots_only:
        return scheduler
    scheduler.add_job(tdx_fetch.run, IntervalTrigger(minutes=settings.tdx_fetch_interval_minutes), id="tdx_fetch", **common)
    scheduler.add_job(backup.run, CronTrigger(hour=settings.backup_hour, minute=0), id="daily_backup", **common)
    scheduler.add_job(integrity_check.run, CronTrigger(hour=3, minute=0), id="integrity_check", **common)
    scheduler.add_job(unsigned_records.run, IntervalTrigger(hours=1), id="unsigned_records", **common)
    return scheduler


def main(*, slots_only: bool = False) -> None:
    settings = get_settings()
    scheduler = build_scheduler(settings, slots_only=slots_only)
    for job in scheduler.get_jobs():
        log.info("scheduled %s: %s", job.id, job.trigger)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass
