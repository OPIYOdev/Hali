"""
Celery Async Task Workers

Schedules all data ingestion and processing tasks.
Beat scheduler drives the periodic task cron.

Schedule (from .env):
  GAUGE_INGEST_INTERVAL_MINUTES     = 30
  RAINFALL_INGEST_INTERVAL_MINUTES  = 60
  SOIL_MOISTURE_INTERVAL_HOURS      = 6
  Crossing status computation       = every 30 minutes (matches gauge)
  Priority score update             = every 24 hours
  Blockage detection re-run         = every 30 days
"""

from celery import Celery
from celery.schedules import crontab
from datetime import timedelta

from app.core.config import get_settings
from app.core.logging import logger

settings = get_settings()

celery_app = Celery(
    "hali",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.workers.tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Africa/Nairobi",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)

# ── Beat schedule ─────────────────────────────────────────────────────────────
celery_app.conf.beat_schedule = {
    "ingest-river-gauges": {
        "task": "app.workers.tasks.task_ingest_river_gauges",
        "schedule": timedelta(minutes=settings.GAUGE_INGEST_INTERVAL_MINUTES),
    },
    "ingest-rainfall": {
        "task": "app.workers.tasks.task_ingest_rainfall",
        "schedule": timedelta(minutes=settings.RAINFALL_INGEST_INTERVAL_MINUTES),
    },
    "update-composite-risk": {
        "task": "app.workers.tasks.task_update_composite_risk",
        "schedule": timedelta(minutes=settings.GAUGE_INGEST_INTERVAL_MINUTES + 5),
        # Runs 5 minutes after gauge ingest to ensure fresh data is available
    },
    "compute-crossing-statuses": {
        "task": "app.workers.tasks.task_compute_crossing_statuses",
        "schedule": timedelta(minutes=30),
    },
    "dispatch-crossing-alerts": {
        "task": "app.workers.tasks.task_dispatch_crossing_alerts",
        "schedule": timedelta(minutes=32),
        # Runs 2 minutes after crossing status update
    },
    "update-soil-moisture": {
        "task": "app.workers.tasks.task_update_soil_moisture",
        "schedule": timedelta(hours=settings.SOIL_MOISTURE_INTERVAL_HOURS),
    },
    "update-priority-scores": {
        "task": "app.workers.tasks.task_update_priority_scores",
        "schedule": timedelta(hours=24),
    },
    "run-blockage-detection": {
        "task": "app.workers.tasks.task_run_blockage_detection",
        "schedule": crontab(day_of_month="1"),  # Monthly re-run
    },
}
