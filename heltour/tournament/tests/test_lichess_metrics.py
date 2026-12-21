import threading
from unittest.mock import patch

import requests
import responses
from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils.crypto import get_random_string

from heltour.api_worker import views, worker
from heltour.celery import app
from heltour.tournament import lichessapi
from heltour.tournament.lichessapi import ApiClientError, ApiWorkerError
from heltour.tournament.tests.testutils import (FakeLichess, MetricAssertions, ShushedLogs,
                                                begin_lichess_login, createCommonLeagueData,
                                                metric_value)

LICHESS_USER = f"{settings.LICHESS_DOMAIN}api/user/someone"


def lichess_call_args(method="GET", max_retries=0):
    return get_random_string(16), "api/user/someone", method, "", {}, 0, max_retries, None


def drain_api_worker():
    drained = threading.Event()
    worker.queue_work(-1, drained.set)
    if not drained.wait(10):
        raise AssertionError("the API worker did not drain its queue")


def raise_error():
    raise RuntimeError("job failed")


class ApiWorkerQueueMetricsTest(MetricAssertions, SimpleTestCase):
    def test_the_queue_counts_waiting_jobs_and_jobs_that_raise(self):
        release, finished, depth_while_running = threading.Event(), threading.Event(), []

        def blocking_job():
            release.wait(10)
            depth_while_running.append(metric_value("heltour_apiworker_queue_depth"))

        depth = metric_value("heltour_apiworker_queue_depth")
        with self.assertMetricChanges(("heltour_apiworker_enqueued_total", {}, 3),
                                      ("heltour_apiworker_queue_wait_seconds_count", {}, 3),
                                      ("heltour_apiworker_job_exceptions_total", {}, 1),
                                      ("heltour_apiworker_queue_depth", {}, 0)):
            worker.queue_work(3, blocking_job)
            worker.queue_work(2, raise_error)
            worker.queue_work(1, finished.set)
            release.set()
            self.assertTrue(finished.wait(10))
        self.assertEqual(depth_while_running, [depth + 2])

    def test_watched_games_is_the_number_of_games_being_watched(self):
        self.addCleanup(worker.watch_games, [])
        cases = [
            (lambda: worker.watch_games(["game1", "game2"]), 2),
            (lambda: worker.add_watch("game3"), 3),
            (lambda: worker.watch_games(["game1"]), 1),
        ]
        for watch, watched in cases:
            watch()
            self.assertEqual(metric_value("heltour_apiworker_watched_games"), watched)


class LichessRequestMetricsTest(ShushedLogs, MetricAssertions, SimpleTestCase):
    def test_each_request_is_timed_and_counted_by_method_and_status(self):
        down = requests.ConnectionError("lichess is down")
        cases = [
            ("GET", responses.GET, {"status": 200}, {"method": "GET", "status": "2xx"}),
            ("POST", responses.POST, {"status": 200}, {"method": "POST", "status": "2xx"}),
            ("DELETE", responses.GET, {"status": 200}, {"method": "GET", "status": "2xx"}),
            ("GET", responses.GET, {"status": 404}, {"method": "GET", "status": "4xx"}),
            ("GET", responses.GET, {"status": 503}, {"method": "GET", "status": "5xx"}),
            ("GET", responses.GET, {"body": down}, {"method": "GET", "status": "exception"}),
        ]
        for method, sent_as, reply, labels in cases:
            with (self.subTest(method=method, labels=labels),
                  responses.RequestsMock() as lichess,
                  self.assertMetricChanges(
                      ("heltour_lichess_api_requests_total", labels, 1),
                      ("heltour_lichess_api_request_duration_seconds_count", {}, 1))):
                lichess.add(sent_as, LICHESS_USER, **reply)
                views._do_lichess_api_call(*lichess_call_args(method))

    def test_a_rate_limited_call_sleeps_retries_and_gives_up_when_retries_run_out(self):
        with (patch.dict(views.retry_wait_times, {0: 0.015625, 1: 0.03125}),
              responses.RequestsMock() as lichess,
              self.assertMetricChanges(
                  ("heltour_lichess_api_requests_total", {"method": "GET", "status": "429"}, 2),
                  ("heltour_lichess_api_retries_total", {}, 1),
                  ("heltour_lichess_api_gave_up_total", {}, 1),
                  ("heltour_lichess_api_rate_limit_sleep_seconds_total", {}, 0.046875))):
            lichess.add(responses.GET, LICHESS_USER, status=429)
            worker.queue_work(0, views._do_lichess_api_call, *lichess_call_args(max_retries=1))
            drain_api_worker()


class LichessClientErrorMetricsTest(MetricAssertions, SimpleTestCase):
    def test_a_failed_call_is_timed_and_counted_by_kind(self):
        cases = [
            ("worker_http", 500, None, ApiWorkerError),
            ("timeout", 200, None, ApiWorkerError),
            ("failed", 200, "", ApiWorkerError),
            ("client_error", 200, "CLIENT-ERROR: [404] not found", ApiClientError),
        ]
        for kind, worker_status, result, error in cases:
            with self.subTest(kind), FakeLichess() as lichess:
                lichess.worker_status = worker_status
                lichess.worker_replies("api/user/someone", result)
                with (self.assertMetricChanges(
                        ("heltour_lichess_client_wait_seconds_count", {"call": "get_user_meta"}, 1),
                        ("heltour_lichess_client_errors_total",
                         {"call": "get_user_meta", "kind": kind}, 1)),
                      self.assertRaises(error)):
                    lichessapi.get_user_meta("someone", timeout=0)


class LoginMetricsTest(ShushedLogs, MetricAssertions, TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()

    def setUp(self):
        self.lichess = self.enterContext(FakeLichess())
        eager = app.conf.task_always_eager
        app.conf.task_always_eager = True
        self.addCleanup(setattr, app.conf, "task_always_eager", eager)

    def complete_login(self, **params):
        return self.client.get(reverse("lichess_auth"), params)

    def test_a_successful_login_counts_the_outcome_and_each_oauth_request(self):
        self.lichess.accepts_login("newplayer")
        state = begin_lichess_login(self.client)
        oauth = "heltour_lichess_oauth_requests_total"
        with self.assertMetricChanges(
                ("heltour_login_attempts_total", {"outcome": "success"}, 1),
                (oauth, {"endpoint": "token", "status": "2xx"}, 1),
                (oauth, {"endpoint": "account", "status": "2xx"}, 1),
                (oauth, {"endpoint": "account/email", "status": "2xx"}, 1)):
            self.complete_login(code="abc", state=state)

    def test_a_failed_login_is_counted_by_outcome(self):
        self.lichess.rejects_login(status=400)
        state = begin_lichess_login(self.client)
        cases = [
            ("missing_code", {"state": state}),
            ("bad_state", {"code": "abc", "state": "tampered"}),
            ("token_error", {"code": "abc", "state": state}),
        ]
        for outcome, params in cases:
            with (self.subTest(outcome), self.assertMetricChanges(
                    ("heltour_login_attempts_total", {"outcome": outcome}, 1))):
                self.complete_login(**params)
