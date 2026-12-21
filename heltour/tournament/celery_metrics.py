import time

import structlog
from celery.signals import (
    task_failure,
    task_postrun,
    task_prerun,
    task_success,
    worker_ready,
)
from django.conf import settings
from prometheus_client import Counter, Gauge, Histogram

from heltour.metrics import set_build_info, start_metrics_server
from heltour.tournament.metrics_collector import register_scrape_collector

logger = structlog.get_logger(__name__)

TASKS_TOTAL = Counter(
    "heltour_celery_tasks", "Celery tasks finished, by outcome", ["task", "outcome"]
)
TASK_DURATION = Histogram(
    "heltour_celery_task_duration_seconds",
    "Time celery tasks spend running",
    ["task"],
    buckets=(0.1, 0.5, 1, 5, 10, 30, 60, 120, 300, 600, 1800, 3600),
)
TASKS_IN_PROGRESS = Gauge(
    "heltour_celery_tasks_in_progress", "Celery tasks currently running", ["task"]
)
LAST_SUCCESS = Gauge(
    "heltour_celery_task_last_success_timestamp_seconds",
    "Unix time of the last successful run of a celery task",
    ["task"],
)


@task_prerun.connect(dispatch_uid="heltour.tournament.celery_metrics.prerun")
def on_task_prerun(task, **kwargs):
    task.request.metrics_started = time.monotonic()
    TASKS_IN_PROGRESS.labels(task.name).inc()


@task_postrun.connect(dispatch_uid="heltour.tournament.celery_metrics.postrun")
def on_task_postrun(task, **kwargs):
    TASK_DURATION.labels(task.name).observe(
        time.monotonic() - task.request.metrics_started
    )
    TASKS_IN_PROGRESS.labels(task.name).dec()


@task_success.connect(dispatch_uid="heltour.tournament.celery_metrics.success")
def on_task_success(sender, **kwargs):
    TASKS_TOTAL.labels(sender.name, "success").inc()
    LAST_SUCCESS.labels(sender.name).set_to_current_time()


@task_failure.connect(dispatch_uid="heltour.tournament.celery_metrics.failure")
def on_task_failure(sender, **kwargs):
    TASKS_TOTAL.labels(sender.name, "failure").inc()


@worker_ready.connect(dispatch_uid="heltour.tournament.celery_metrics.ready")
def on_worker_ready(**kwargs):
    try:
        set_build_info("celery")
        register_scrape_collector()
    except Exception as error:
        logger.error("metrics setup failed", error=str(error))
    start_metrics_server(settings.METRICS_PORT)
