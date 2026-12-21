import logging
import re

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
_QUERY_STRING = re.compile(r"\?\S*")
_TASK_SUCCEEDED = "Task %(name)s[%(id)s] succeeded in %(runtime)ss"


def is_sensitive_key(key: str) -> bool:
    key = key.lower()
    return key in _SENSITIVE_KEYS or any(part in key for part in _SENSITIVE_KEY_PARTS)


def redact_text(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class TrimForeignRecords(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "django.server":
            record.msg = _QUERY_STRING.sub("", record.getMessage())
            record.args = ()
        if (
            record.name.startswith("celery")
            and isinstance(record.args, dict)
            and "return_value" in record.args
        ):
            record.msg = _TASK_SUCCEEDED
        return True


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact_text(super().format(record))


def logging_config(log_level: str) -> dict:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "()": RedactingFormatter,
                "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            },
        },
        "filters": {
            "trim_foreign_records": {"()": TrimForeignRecords},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "standard",
                "filters": ["trim_foreign_records"],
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
