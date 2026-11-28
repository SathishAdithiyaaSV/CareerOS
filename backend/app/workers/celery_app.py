from celery import Celery

from app.core.config import get_settings

celery_app = Celery("careeros", broker=get_settings().redis_url, include=["app.workers.tasks"])
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"global_keyprefix": "careeros:"},
    beat_schedule={"recover-pending-discovery": {"task": "careeros.recover_pending_discovery", "schedule": 60.0},
                   "schedule-gmail": {"task": "careeros.schedule_gmail", "schedule": 600.0},
                   "schedule-sources": {"task": "careeros.schedule_sources", "schedule": 300.0}},
)
