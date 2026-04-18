from celery import Celery

from app.config import settings

celery_app = Celery(
    "nsam",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.scan_tasks", "app.tasks.alert_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=60 * 60 * 24,
)

celery_app.conf.beat_schedule = {
    "check-pending-scans-every-minute": {
        "task": "app.tasks.scan_tasks.check_pending_scans",
        "schedule": 60.0,
    },
}
