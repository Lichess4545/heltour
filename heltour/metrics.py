import structlog
from prometheus_client import REGISTRY, Gauge, start_http_server

from heltour.settings.environment import HELTOUR_VERSION

BUILD_INFO = Gauge(
    "heltour_build_info",
    "Version of heltour running in this process",
    ["version", "app"],
    multiprocess_mode="livemax",
)


def set_build_info(app):
    BUILD_INFO.labels(version=HELTOUR_VERSION, app=app).set(1)


def start_metrics_server(port, registry=REGISTRY):
    try:
        start_http_server(port, registry=registry)
    except Exception as error:
        structlog.get_logger(__name__).error(
            "metrics server failed to start", port=port, error=str(error)
        )


def status_label(response):
    if response is None:
        return "exception"
    if response.status_code == 429:
        return "429"
    return f"{response.status_code // 100}xx"
