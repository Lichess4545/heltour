import structlog
from django.urls import Resolver404, resolve
from gunicorn import glogging

from heltour import logs


def scrub_path(path: str) -> str:
    try:
        match = resolve(path)
    except Resolver404:
        return path
    for key, value in match.kwargs.items():
        if value and logs.is_sensitive_key(key):
            path = path.replace(f"/{value}", f"/{logs.REDACTED}")
    return path


class GunicornLogger(glogging.Logger):
    def setup(self, cfg) -> None:
        from heltour.settings.environment import HELTOUR_LOG_FORMAT, LOG_LEVEL

        logs.configure(HELTOUR_LOG_FORMAT, LOG_LEVEL)
        for log in (self.error_log, self.access_log):
            log.handlers.clear()
            log.propagate = True
            log.setLevel(LOG_LEVEL)

    def access(self, resp, req, environ, request_time) -> None:
        structlog.get_logger("gunicorn.access").info(
            "request handled",
            http_method=environ.get("REQUEST_METHOD"),
            path=scrub_path(environ.get("PATH_INFO", "")),
            http_status=int(str(resp.status).split(None, 1)[0]),
            response_bytes=getattr(resp, "sent", None),
            duration_ms=round(request_time.total_seconds() * 1000),
        )
