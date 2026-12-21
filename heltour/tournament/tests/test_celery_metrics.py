import time
import uuid
from datetime import UTC, datetime

import redis
from celery import shared_task
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django_celery_beat.models import IntervalSchedule, PeriodicTask

from heltour.tournament.models import ModRequest, Registration, Round
from heltour.tournament.tests.testutils import (FakeChat, MetricAssertions, ShushedLogs,
                                                create_lone_pairing, create_reg,
                                                create_team_pairing, createCommonLeagueData,
                                                free_port, get_player, get_season, league_tag,
                                                metric_value, scrape_collector,
                                                set_season_state, start_round)

PROBE = "heltour.tests.metrics_probe"
LONE = league_tag("lone")
TEAM = league_tag("team")
LATER = datetime(2030, 1, 1, tzinfo=UTC)


@shared_task(name=PROBE)
def probe(fail):
    if fail:
        raise RuntimeError("probe failed")
    return metric_value("heltour_celery_tasks_in_progress", {"task": PROBE})


class CeleryTaskMetricsTest(ShushedLogs, MetricAssertions, SimpleTestCase):
    def test_a_successful_task_is_counted_timed_stamped_and_in_progress_while_it_runs(self):
        in_progress = metric_value("heltour_celery_tasks_in_progress", {"task": PROBE})
        with self.assertMetricChanges(
                ("heltour_celery_tasks_total", {"task": PROBE, "outcome": "success"}, 1),
                ("heltour_celery_task_duration_seconds_count", {"task": PROBE}, 1),
                ("heltour_celery_tasks_in_progress", {"task": PROBE}, 0)):
            result = probe.apply(args=[False])
        self.assertEqual(result.get(), in_progress + 1)
        last_success = "heltour_celery_task_last_success_timestamp_seconds"
        self.assertAlmostEqual(metric_value(last_success, {"task": PROBE}), time.time(), delta=5)

    def test_a_failing_task_is_counted_as_a_failure_and_leaves_no_task_in_progress(self):
        with self.assertMetricChanges(
                ("heltour_celery_tasks_total", {"task": PROBE, "outcome": "failure"}, 1),
                ("heltour_celery_tasks_total", {"task": PROBE, "outcome": "success"}, 0),
                ("heltour_celery_tasks_in_progress", {"task": PROBE}, 0)):
            probe.apply(args=[True])


class ScrapeCollectorFixture(FakeChat):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()


class ScrapeCollectorMetricsTest(ScrapeCollectorFixture, TestCase):
    def test_registrations_are_counted_by_status_in_uncompleted_seasons_open_or_active(self):
        for name in ("PendingOne", "PendingTwo", "Approved"):
            create_reg(get_season("lone"), name)
        Registration.objects.filter(player__lichess_username="Approved").update(status="approved")
        counted = {(LONE, "pending"): 2, (LONE, "approved"): 1}
        cases = [
            ({"is_active": True}, counted),
            ({"registration_open": True}, counted),
            ({}, {}),
            ({"is_active": True, "is_completed": True}, {}),
            ({"registration_open": True, "is_completed": True}, {}),
        ]
        for season_state, expected in cases:
            with self.subTest(**season_state):
                set_season_state("lone", **season_state)
                self.assertEqual(scrape_collector()["heltour_season_registrations"], expected)

    def test_current_round_pairings_are_counted_by_state_in_lone_and_team_leagues(self):
        lone_round = start_round("lone")
        create_lone_pairing(lone_round, "Player1", "Player2")
        create_lone_pairing(lone_round, "Player3", "Player4", scheduled_time=LATER)
        create_lone_pairing(lone_round, "Player5", "Player6", game_link="https://lichess.org/a")
        create_lone_pairing(lone_round, "Player7", "Player8", game_link="https://lichess.org/b",
                            result="1-0")
        create_team_pairing(start_round("team"), {}, {"scheduled_time": LATER})
        self.assertEqual(scrape_collector()["heltour_current_round_pairings"], {
            (LONE, "unscheduled"): 1, (LONE, "scheduled"): 1, (LONE, "in_progress"): 1,
            (LONE, "finished"): 1, (TEAM, "unscheduled"): 1, (TEAM, "scheduled"): 1})

    def test_pairings_outside_a_published_open_round_of_an_active_season_are_not_counted(self):
        round_ = start_round("lone")
        create_lone_pairing(round_, "Player1", "Player2")
        cases = [
            ("unpublished round", {"publish_pairings": False}, {}),
            ("completed round", {"is_completed": True}, {}),
            ("inactive season", {}, {"is_active": False}),
            ("completed season", {}, {"is_completed": True}),
        ]
        for name, round_state, season_state in cases:
            with self.subTest(name):
                Round.objects.filter(pk=round_.pk).update(
                    **{"publish_pairings": True, "is_completed": False, **round_state})
                set_season_state("lone", **{"is_active": True, **season_state})
                self.assertEqual(scrape_collector()["heltour_current_round_pairings"], {})

    def test_pending_mod_requests_in_active_seasons_are_counted_by_type(self):
        set_season_state("lone", is_active=True)
        for league_type, status in (("lone", "pending"), ("lone", "pending"),
                                    ("lone", "approved"), ("team", "pending")):
            ModRequest.objects.create(season=get_season(league_type), type="claim_loss",
                                      requester=get_player("Player1"), status=status)
        self.assertEqual(scrape_collector()["heltour_mod_requests_pending"],
                         {(LONE, "claim_loss"): 2})

    def test_beat_reports_the_latest_run_of_each_periodic_task_that_has_run(self):
        every_minute = IntervalSchedule.objects.create(every=1, period=IntervalSchedule.MINUTES)
        for name, task, last_run_at in (("early", "tasks.ran", LATER.replace(hour=11)),
                                        ("late", "tasks.ran", LATER.replace(hour=12)),
                                        ("never", "tasks.never_ran", None)):
            PeriodicTask.objects.create(name=name, task=task, interval=every_minute,
                                        last_run_at=last_run_at)
        self.assertEqual(scrape_collector()["heltour_celery_beat_last_run_timestamp_seconds"],
                         {("tasks.ran",): LATER.replace(hour=12).timestamp()})

    def test_queue_depth_is_the_length_of_the_default_queue_on_the_broker(self):
        queue = f"heltour-metrics-test-{uuid.uuid4()}"
        broker = redis.Redis.from_url(settings.CELERY_BROKER_URL)
        self.addCleanup(broker.close)
        self.addCleanup(broker.delete, queue)
        broker.rpush(queue, "one", "two", "three")
        with override_settings(CELERY_TASK_DEFAULT_QUEUE=queue):
            self.assertEqual(scrape_collector()["heltour_celery_queue_depth"], {(): 3})


class ScrapeCollectorFailureMetricsTest(ShushedLogs, MetricAssertions, ScrapeCollectorFixture, TestCase):
    def test_an_unreachable_broker_drops_only_the_queue_depth_and_counts_the_error(self):
        set_season_state("lone", is_active=True)
        create_reg(get_season("lone"), "Pending")
        with (override_settings(CELERY_BROKER_URL=f"redis://127.0.0.1:{free_port()}/0"),
              self.assertMetricChanges(
                  ("heltour_collector_errors_total", {"collector": "celery_queue_depth"}, 1))):
            state = scrape_collector()
        self.assertNotIn("heltour_celery_queue_depth", state)
        self.assertEqual(state["heltour_season_registrations"], {(LONE, "pending"): 1})
