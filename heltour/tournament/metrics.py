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
