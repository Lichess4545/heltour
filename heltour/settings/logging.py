from heltour.logs import configure_structlog, logging_config

from .environment import HELTOUR_LOG_FORMAT, LOG_LEVEL

LOGGING = logging_config(HELTOUR_LOG_FORMAT, LOG_LEVEL)

configure_structlog()
