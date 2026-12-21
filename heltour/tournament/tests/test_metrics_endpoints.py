import importlib
import os
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import clear_url_caches, reverse
from prometheus_client import REGISTRY

import heltour.urls
from heltour import gunicorn_conf
from heltour import settings as project_settings
from heltour.metrics import start_metrics_server
from heltour.tournament import metrics_collector
from heltour.tournament.celery_metrics import on_worker_ready
from heltour.tournament.tests.testutils import (MetricAssertions, ShushedLogs, free_port,
                                                scrape_metrics_port)

GUNICORN_WORKER = """
import os, sys
from types import SimpleNamespace
from heltour import gunicorn_conf
worker = SimpleNamespace(pid=os.getpid())
hooks = {
    "post_fork": lambda: gunicorn_conf.post_fork(None, worker),
    "pre_request": lambda: gunicorn_conf.pre_request(worker, None),
    "post_request": lambda: gunicorn_conf.post_request(worker, None, {}, None),
    "worker_abort": lambda: gunicorn_conf.worker_abort(worker),
}
for hook in sys.argv[1:]:
    hooks[hook]()
print(worker.pid)
"""


def multiprocess_dir(path):
    return patch.dict(os.environ, {"PROMETHEUS_MULTIPROC_DIR": path})


def run_gunicorn_worker(*hooks, app):
    worker = subprocess.run([sys.executable, "-c", GUNICORN_WORKER, *hooks],
                            env={**os.environ, "HELTOUR_APP": app}, capture_output=True,
                            cwd=Path(gunicorn_conf.__file__).parent.parent, text=True, check=True)
    return int(worker.stdout)


@contextmanager
def site_urls_built_with(debug):
    with patch.object(project_settings, "DEBUG", debug):
        importlib.reload(heltour.urls)
    clear_url_caches()
    try:
        yield
    finally:
        importlib.reload(heltour.urls)
        clear_url_caches()


@contextmanager
def global_registry_restored():
    added = []
    original = REGISTRY.register

    def register(collector):
        original(collector)
        added.append(collector)

    try:
        with (patch.object(REGISTRY, "register", register),
              patch.object(metrics_collector, "registered", False)):
            yield
    finally:
        for collector in added:
            REGISTRY.unregister(collector)


class GunicornMasterMetricsTest(MetricAssertions, SimpleTestCase):
    def test_the_master_serves_what_its_live_workers_record_and_counts_a_worker_exit(self):
        port = free_port()
        with tempfile.TemporaryDirectory() as directory, multiprocess_dir(directory):
            with patch("heltour.gunicorn_conf.METRICS_PORT", port):
                gunicorn_conf.when_ready(server=None)
            pid = run_gunicorn_worker("post_fork", "pre_request", "pre_request", "post_request",
                                      "worker_abort", app="api_worker")
            metrics = scrape_metrics_port(port)
            self.assertEqual(metrics["heltour_gunicorn_worker_starts_total"], {(): 1})
            self.assertEqual(metrics["heltour_gunicorn_workers"], {(): 1})
            self.assertEqual(metrics["heltour_gunicorn_requests_in_progress"], {(): 1})
            self.assertEqual(metrics["heltour_gunicorn_worker_aborts_total"], {(): 1})
            self.assertEqual(metrics["heltour_build_info"],
                             {("apiworker", settings.HELTOUR_VERSION): 1})
            with self.assertMetricChanges(("heltour_gunicorn_worker_exits_total", {}, 1)):
                gunicorn_conf.child_exit(None, SimpleNamespace(pid=pid))
            self.assertNotIn("heltour_gunicorn_workers", scrape_metrics_port(port))


class CeleryWorkerMetricsEndpointTest(SimpleTestCase):
    def test_a_ready_worker_serves_parseable_openmetrics_with_build_info_and_league_state(self):
        port = free_port()
        with global_registry_restored(), override_settings(METRICS_PORT=port):
            on_worker_ready()
            metrics = scrape_metrics_port(port)
        self.assertEqual(metrics["heltour_build_info"][("celery", settings.HELTOUR_VERSION)], 1)
        state = {"heltour_season_registrations", "heltour_current_round_pairings",
                 "heltour_mod_requests_pending", "heltour_celery_queue_depth",
                 "heltour_celery_beat_last_run_timestamp_seconds"}
        self.assertEqual(state - metrics.keys(), set())


class MetricsStartupFailureTest(ShushedLogs, SimpleTestCase):
    def test_a_metrics_endpoint_that_cannot_start_leaves_the_process_running(self):
        with socket.socket() as taken, multiprocess_dir("/nonexistent/heltour-metrics"):
            taken.bind(("", 0))
            taken.listen()
            cases = {
                "port already taken": lambda: start_metrics_server(taken.getsockname()[1]),
                "missing multiprocess directory": lambda: gunicorn_conf.when_ready(server=None),
            }
            for name, start in cases.items():
                with self.subTest(name):
                    start()


class DjangoMetricsTest(MetricAssertions, TestCase):
    def test_requests_queries_and_cache_reads_are_counted(self):
        cases = [
            (lambda: self.client.get(reverse("login_failed")),
             "django_http_responses_total_by_status_view_method_total",
             {"status": "200", "view": "login_failed", "method": "GET"}),
            (lambda: connection.cursor().execute("SELECT 1"),
             "django_db_execute_total", {"alias": "default", "vendor": "postgresql"}),
            (lambda: cache.get("heltour-metrics-test"),
             "django_cache_get_total", {"backend": "redis"}),
        ]
        for action, metric, labels in cases:
            with self.subTest(metric), self.assertMetricChanges((metric, labels, 1)):
                action()

    def test_the_site_serves_metrics_only_in_debug(self):
        for debug in (False, True):
            with self.subTest(debug=debug), site_urls_built_with(debug=debug):
                status = self.client.get("/metrics").status_code
                self.assertEqual(status == 200, debug, f"GET /metrics answered {status}")
