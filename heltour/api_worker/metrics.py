from prometheus_client import Counter, Gauge, Histogram

from heltour.metrics import status_label

QUEUE_DEPTH = Gauge(
    "heltour_apiworker_queue_depth",
    "Jobs waiting in the API worker queue",
    multiprocess_mode="livesum",
)
ENQUEUED = Counter("heltour_apiworker_enqueued", "Jobs put on the API worker queue")
QUEUE_WAIT = Histogram(
    "heltour_apiworker_queue_wait_seconds",
    "Time jobs wait in the API worker queue before running",
    buckets=(0.1, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600, 1800),
)
JOB_EXCEPTIONS = Counter(
    "heltour_apiworker_job_exceptions", "Queued jobs that raised an exception"
)
REQUESTS = Counter(
    "heltour_lichess_api_requests", "Lichess API request attempts", ["method", "status"]
)
REQUEST_DURATION = Histogram(
    "heltour_lichess_api_request_duration_seconds", "Time spent in lichess API requests"
)
RETRIES = Counter(
    "heltour_lichess_api_retries", "Lichess API calls queued for another attempt"
)
GAVE_UP = Counter(
    "heltour_lichess_api_gave_up",
    "Lichess API calls abandoned after exhausting retries",
)
RATE_LIMIT_SLEEP = Counter(
    "heltour_lichess_api_rate_limit_sleep_seconds",
    "Seconds the API worker slept after a lichess rate limit response",
)
WS_DISCONNECTS = Counter(
    "heltour_apiworker_ws_disconnects",
    "Established websocket connections to lichess that ended",
)
WS_CONNECTED = Gauge(
    "heltour_apiworker_ws_connected",
    "Whether the lichess websocket is connected",
    multiprocess_mode="livesum",
)
WATCHED_GAMES = Gauge(
    "heltour_apiworker_watched_games",
    "Games being watched over the lichess websocket",
    multiprocess_mode="liveall",
)


def count_request(method, response):
    REQUESTS.labels("POST" if method == "POST" else "GET", status_label(response)).inc()
