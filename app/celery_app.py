# === Celery Worker Configuration ===
from celery import Celery
import os

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "invoice_processor",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=[
        "app.tasks.processing",
    ],
)

celery_app.conf.update(
    task_routes={
        "app.tasks.processing.process_invoice_task": {"queue": "ocr_processing"},
    },
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=120,
    task_time_limit=180,
    result_expires=3600,
    worker_concurrency=2,
    worker_max_tasks_per_child=50,
    worker_send_task_events=True,
    task_send_sent_event=True,
)
