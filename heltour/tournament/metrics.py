import functools

from django.conf import settings
from prometheus_client import Counter, Histogram

LICHESS_CLIENT_WAIT = Histogram(
    "heltour_lichess_client_wait_seconds",
    "Time a caller waits for the API worker to deliver a lichess result",
    ["call"],
    buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600, 1800),
)
LICHESS_CLIENT_ERRORS = Counter(
    "heltour_lichess_client_errors",
    "Lichess client calls that failed, by kind of failure",
    ["call", "kind"],
)
LICHESS_OAUTH_REQUESTS = Counter(
    "heltour_lichess_oauth_requests",
    "Requests made to the lichess OAuth endpoints",
    ["endpoint", "status"],
)
LOGIN_ATTEMPTS = Counter(
    "heltour_login_attempts",
    "Login attempts completed through lichess OAuth, by outcome",
    ["outcome"],
)
CHAT_OPERATIONS = Counter(
    "heltour_chat_operations",
    "Operations run against the chat service",
    ["backend", "operation"],
)
CHAT_OPERATION_DURATION = Histogram(
    "heltour_chat_operation_duration_seconds",
    "Time spent in a chat service operation",
    ["backend", "operation"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120),
)
CHAT_ERRORS = Counter(
    "heltour_chat_errors", "Chat service operations that failed", ["backend"]
)
ZULIP_RATE_LIMITED = Counter(
    "heltour_zulip_rate_limited", "Responses from Zulip that hit its rate limit"
)
EMAILS = Counter(
    "heltour_emails", "Emails handed to the SMTP backend, by outcome", ["outcome"]
)
REGISTRATIONS = Counter(
    "heltour_registrations",
    "Registrations created, approved or rejected",
    ["league", "event"],
)
PAIRINGS_PUBLISHED = Counter(
    "heltour_pairings_published", "Rounds whose pairings were published", ["league"]
)
GAME_RESULTS = Counter(
    "heltour_game_results", "Game results recorded on a pairing", ["league", "result"]
)
GAMES_SCHEDULED = Counter(
    "heltour_games_scheduled", "Scheduled times set on a pairing", ["league"]
)
GAMES_STARTED = Counter(
    "heltour_games_started", "Games started through lichess bulk pairing", ["league"]
)
OAUTH_TOKENS_EXPIRED = Counter(
    "heltour_oauth_tokens_expired", "OAuth tokens expired after lichess rejected them"
)
ALTERNATE_EVENTS = Counter(
    "heltour_alternate_events", "Alternate search events", ["league", "event"]
)
AUTOMOD_ACTIONS = Counter(
    "heltour_automod_actions",
    "Warnings and cards given or revoked by automod",
    ["league", "action"],
)


def mark_chat_error():
    CHAT_ERRORS.labels(settings.USE_CHATBACKEND).inc()


def chat_operation(method):
    @functools.wraps(method)
    def wrapper(*args, **kwargs):
        labels = (settings.USE_CHATBACKEND, method.__name__)
        CHAT_OPERATIONS.labels(*labels).inc()
        try:
            with CHAT_OPERATION_DURATION.labels(*labels).time():
                return method(*args, **kwargs)
        except Exception:
            mark_chat_error()
            raise

    return wrapper


def choice_label(value, choices):
    return value if any(value == choice for choice, _ in choices) else "other"


def pairing_league_label(pairing):
    try:
        return pairing.get_league().tag
    except Exception:
        return "unknown"
