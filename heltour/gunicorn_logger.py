import logging.config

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
        from heltour.settings.environment import LOG_LEVEL

        logging.config.dictConfig(logs.logging_config(LOG_LEVEL))
        for log in (self.error_log, self.access_log):
            log.handlers.clear()
            log.propagate = True
            log.setLevel(LOG_LEVEL)

    def access(self, resp, req, environ, request_time) -> None:
        self.access_log.info(
            "%s %s %s %s %sms",
            environ.get("REQUEST_METHOD"),
            scrub_path(environ.get("PATH_INFO", "")),
            str(resp.status).split(None, 1)[0],
            getattr(resp, "sent", None),
            round(request_time.total_seconds() * 1000),
        )
