import json
import logging.config
import re
import sys
from smtplib import SMTPException

import structlog
from django.core.exceptions import ImproperlyConfigured

FORMATS = ("text", "json")
REDACTED = "[redacted]"

_SENSITIVE_KEY_PARTS = (
    "token",
    "password",
    "passwd",
    "secret",
    "authorization",
    "email",
    "cookie",
    "webhook",
)
_SENSITIVE_KEYS = frozenset({"code", "code_verifier", "state"})
_OWN_KEYS = frozenset({"event", "level", "logger", "timestamp", "exception"})

_PATTERNS = (
    (re.compile(r"://[^/\s:@]+:[^/\s@]+@"), f"://{REDACTED}@"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), "[email]"),
    (re.compile(r"\bli[opu]_[A-Za-z0-9]+"), "[token]"),
    (re.compile(r"\bxox[a-z]-[A-Za-z0-9-]+"), "[token]"),
    (re.compile(r"\b(Bearer|Basic) +[A-Za-z0-9._~+/=-]+"), r"\1 [token]"),
    (
        re.compile(
            r"(?i)(?<![A-Za-z0-9_])"
            r"((?:access_|refresh_|api_)?token|code|code_verifier|state|secret|password)"
            r"=[^&\s\"']+"
        ),
        rf"\1={REDACTED}",
    ),
    (
        re.compile(r"/services/[A-Za-z0-9]+(?:/[A-Za-z0-9]+)*"),
        f"/services/{REDACTED}",
    ),
    (re.compile(r"/login/[A-Za-z0-9_-]+"), f"/login/{REDACTED}"),
)
_PLAIN_TEXT_VALUE = re.compile(r"[^\s=\"']+")
_QUERY_STRING = re.compile(r"\?\S*")

_SUBJECTS = {
    "league": lambda league: {"league": league.tag},
    "round_": lambda round_: {"season_id": round_.season_id, "round_id": round_.pk},
    "pairing": lambda pairing: {"pairing_id": pairing.pk},
    "player": lambda player: {
        "player_id": player.pk,
        "lichess_user": player.lichess_username,
    },
    "registration": lambda registration: {
        "registration_id": registration.pk,
        "lichess_user": registration.lichess_username,
    },
    "response": lambda response: {
        "http_status": response.status_code,
        "response_bytes": len(response.text),
    },
}
_PRIVATE_ERRORS = (SMTPException,)


class Logger(structlog.stdlib.BoundLogger):
    def about(self, **subjects):
        fields = {}
        for kind, subject in subjects.items():
            fields.update(_SUBJECTS[kind](subject))
        return self.bind(**fields)


def _has_private_message(error) -> bool:
    while error is not None:
        if isinstance(error, _PRIVATE_ERRORS) or not getattr(
            error, "log_message", True
        ):
            return True
        error = error.__cause__ or error.__context__
    return False


def describe_errors(logger, method_name, event_dict):
    error = event_dict.get("error")
    if isinstance(error, BaseException):
        event_dict["error_type"] = type(error).__name__
        if str(error) and not _has_private_message(error):
            event_dict["error"] = str(error)
        else:
            del event_dict["error"]
    if event_dict.get("exc_info") is True:
        raised = sys.exc_info()[1]
        if _has_private_message(raised):
            event_dict["exc_info"] = False
            event_dict["error_type"] = type(raised).__name__
    return event_dict


def is_sensitive_key(key: str) -> bool:
    key = key.lower()
    return key in _SENSITIVE_KEYS or any(part in key for part in _SENSITIVE_KEY_PARTS)


def redact_text(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_value(value):
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, bytes):
        return redact_text(value.decode(errors="replace"))
    if isinstance(value, dict):
        return {
            str(key): REDACTED if is_sensitive_key(str(key)) else redact_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [redact_value(item) for item in value]
    return redact_text(str(value))


def redact(logger, method_name, event_dict):
    return {
        key: REDACTED
        if key not in _OWN_KEYS and is_sensitive_key(key)
        else redact_value(value)
        for key, value in event_dict.items()
    }


def trim_foreign_records(logger, method_name, event_dict):
    record = event_dict.get("_record")
    name = record.name if record is not None else ""
    if name.startswith("django"):
        event_dict.pop("request", None)
        event_dict.pop("server_time", None)
    if name == "django.server":
        event_dict["event"] = _QUERY_STRING.sub("", str(event_dict.get("event", "")))
    if name.startswith("celery"):
        task = event_dict.pop("data", None)
        if isinstance(task, dict) and "id" in task and "name" in task:
            event_dict["task_id"] = task["id"]
            event_dict["task_name"] = task["name"]
            if "return_value" in task:
                event_dict["event"] = "task succeeded"
                event_dict["runtime_seconds"] = task.get("runtime")
    return event_dict


def _text_value(value) -> str:
    if isinstance(value, str) and _PLAIN_TEXT_VALUE.fullmatch(value):
        return value
    return json.dumps(value, default=str)


def render_text(logger, method_name, event_dict) -> str:
    timestamp = event_dict.pop("timestamp", "")
    level = str(event_dict.pop("level", "")).upper()
    name = event_dict.pop("logger", "")
    event = event_dict.pop("event", "")
    exception = event_dict.pop("exception", None)
    line = f"{timestamp} [{level}] {name}: {event}"
    for key, value in event_dict.items():
        line += f" {key}={_text_value(value)}"
    if exception:
        line += f"\n{exception}"
    return line


_RENDERERS = {
    "text": render_text,
    "json": structlog.processors.JSONRenderer(default=str),
}

_PRE_CHAIN = [
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.ExtraAdder(),
    structlog.processors.TimeStamper(fmt="iso", utc=True),
    trim_foreign_records,
]


def logging_config(log_format: str, log_level: str) -> dict:
    if log_format not in FORMATS:
        raise ImproperlyConfigured(
            f"HELTOUR_LOG_FORMAT must be one of {', '.join(FORMATS)}, "
            f"but it is {log_format!r}"
        )
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "structured": {
                "()": structlog.stdlib.ProcessorFormatter,
                "foreign_pre_chain": _PRE_CHAIN,
                "processors": [
                    structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                    structlog.processors.format_exc_info,
                    redact,
                    _RENDERERS[log_format],
                ],
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": "structured",
            },
        },
        "root": {
            "handlers": ["console"],
            "level": log_level,
        },
        "loggers": {
            "django": {"handlers": [], "level": "INFO", "propagate": True},
            "django.server": {"handlers": [], "level": "INFO", "propagate": True},
        },
    }


def configure_structlog() -> None:
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            describe_errors,
            structlog.stdlib.render_to_log_kwargs,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=Logger,
        cache_logger_on_first_use=True,
    )


def configure(log_format: str, log_level: str) -> None:
    logging.config.dictConfig(logging_config(log_format, log_level))
    configure_structlog()
