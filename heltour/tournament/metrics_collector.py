import redis
import structlog
from django.conf import settings
from django.db import connection
from django.db.models import Case, CharField, Count, F, Max, Q, Value, When
from django.db.models.functions import Coalesce
from django_celery_beat.models import PeriodicTask
from prometheus_client import REGISTRY, Counter
from prometheus_client.core import GaugeMetricFamily

from heltour.tournament import models

logger = structlog.get_logger(__name__)

COLLECTOR_ERRORS = Counter(
    "heltour_collector_errors",
    "Scrape-time state families that failed to build",
    ["collector"],
)

PAIRING_STATE = Case(
    When(~Q(result=""), then=Value("finished")),
    When(~Q(game_link=""), then=Value("in_progress")),
    When(scheduled_time__isnull=False, then=Value("scheduled")),
    default=Value("unscheduled"),
    output_field=CharField(),
)

registered = False


def season_registrations():
    return (
        models.Registration.objects.nocache()
        .filter(
            Q(season__is_active=True) | Q(season__registration_open=True),
            season__is_completed=False,
        )
        .values("status", league=F("season__league__tag"))
        .annotate(value=Count("pk"))
    )


def current_round_pairings():
    current_rounds = models.Round.objects.nocache().filter(
        is_completed=False,
        publish_pairings=True,
        season__is_active=True,
        season__is_completed=False,
    )
    return (
        models.PlayerPairing.objects.nocache()
        .filter(
            Q(loneplayerpairing__round__in=current_rounds)
            | Q(teamplayerpairing__team_pairing__round__in=current_rounds)
        )
        .values(
            state=PAIRING_STATE,
            league=Coalesce(
                "loneplayerpairing__round__season__league__tag",
                "teamplayerpairing__team_pairing__round__season__league__tag",
            ),
        )
        .annotate(value=Count("pk"))
    )


def mod_requests_pending():
    return (
        models.ModRequest.objects.nocache()
        .filter(status="pending", season__is_active=True, season__is_completed=False)
        .values("type", league=F("season__league__tag"))
        .annotate(value=Count("pk"))
    )


def celery_queue_depth():
    with redis.Redis.from_url(
        settings.CELERY_BROKER_URL, socket_timeout=2, socket_connect_timeout=2
    ) as client:
        return [{"value": client.llen(settings.CELERY_TASK_DEFAULT_QUEUE)}]


def celery_beat_last_run_timestamp_seconds():
    rows = (
        PeriodicTask.objects.filter(last_run_at__isnull=False)
        .values("task")
        .annotate(ran=Max("last_run_at"))
    )
    return [{"task": row["task"], "value": row["ran"].timestamp()} for row in rows]


FAMILIES = [
    (
        "season_registrations",
        "Registrations by status in uncompleted seasons that are active or open "
        "for registration",
        ["league", "status"],
        season_registrations,
    ),
    (
        "current_round_pairings",
        "Pairings of the current round by state",
        ["league", "state"],
        current_round_pairings,
    ),
    (
        "mod_requests_pending",
        "Pending mod requests by type",
        ["league", "type"],
        mod_requests_pending,
    ),
    (
        "celery_queue_depth",
        "Tasks waiting in the default celery queue",
        [],
        celery_queue_depth,
    ),
    (
        "celery_beat_last_run_timestamp_seconds",
        "Unix time of the last run of a periodic task",
        ["task"],
        celery_beat_last_run_timestamp_seconds,
    ),
]


def build(name, documentation, labels, rows):
    family = GaugeMetricFamily(f"heltour_{name}", documentation, labels=labels)
    for row in rows():
        family.add_metric([row[label] for label in labels], row["value"])
    return family


class ScrapeCollector:
    def describe(self):
        return []

    def collect(self):
        try:
            for name, documentation, labels, rows in FAMILIES:
                try:
                    family = build(name, documentation, labels, rows)
                except Exception as error:
                    COLLECTOR_ERRORS.labels(name).inc()
                    logger.warning(
                        "scrape collector failed", collector=name, error=str(error)
                    )
                    continue
                yield family
        finally:
            connection.close()


def register_scrape_collector():
    global registered
    if not registered:
        REGISTRY.register(ScrapeCollector())
        registered = True
