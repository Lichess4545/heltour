import os

import structlog
from prometheus_client import CollectorRegistry, Counter, Gauge, multiprocess

from heltour.metrics import set_build_info, start_metrics_server
from heltour.settings.environment import METRICS_PORT

WORKER_STARTS = Counter("heltour_gunicorn_worker_starts", "Gunicorn workers started")
WORKER_EXITS = Counter("heltour_gunicorn_worker_exits", "Gunicorn workers exited")
WORKER_ABORTS = Counter(
    "heltour_gunicorn_worker_aborts", "Gunicorn workers aborted by the master"
)
WORKERS = Gauge(
    "heltour_gunicorn_workers", "Live gunicorn workers", multiprocess_mode="livesum"
)
REQUESTS_IN_PROGRESS = Gauge(
    "heltour_gunicorn_requests_in_progress",
    "Requests currently being handled by gunicorn workers",
    multiprocess_mode="livesum",
)


def when_ready(server):
    logger = structlog.get_logger(__name__)
    if "PROMETHEUS_MULTIPROC_DIR" not in os.environ:
        logger.info("metrics not served: PROMETHEUS_MULTIPROC_DIR is not set")
        return
    try:
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
    except Exception as error:
        logger.error("metrics not served", error=str(error))
        return
    start_metrics_server(METRICS_PORT, registry)


def post_fork(server, worker):
    WORKER_STARTS.inc()
    WORKERS.set(1)
    app = "apiworker" if os.environ.get("HELTOUR_APP") == "api_worker" else "web"
    set_build_info(app)


def child_exit(server, worker):
    WORKER_EXITS.inc()
    if "PROMETHEUS_MULTIPROC_DIR" in os.environ:
        multiprocess.mark_process_dead(worker.pid)


def worker_abort(worker):
    WORKER_ABORTS.inc()


def pre_request(worker, req):
    REQUESTS_IN_PROGRESS.inc()


def post_request(worker, req, environ, resp):
    REQUESTS_IN_PROGRESS.dec()
