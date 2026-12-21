import logging

from celery.signals import worker_ready
from django.conf import settings
from django.utils import timezone

from heltour.tournament.chatbackend import channel_message, link
from heltour.tournament.context_processors import release_url

logger = logging.getLogger(__name__)


def announce_start() -> None:
    version = settings.HELTOUR_VERSION
    changelog = release_url(version)
    name = f"heltour v{version}" if changelog else f"heltour {version}"
    if not settings.STATUS_CHANNEL:
        logger.info(
            "%s started, status not posted because no status channel is configured",
            name,
        )
        return
    try:
        text = f":rocket: {name} started"
        if changelog:
            text += f" — {link(text='changelog', url=changelog)}"
        channel_message(
            channel=settings.STATUS_CHANNEL,
            topic=f"{name} {timezone.now():%Y-%m-%d}",
            text=text,
        )
    except Exception as error:
        logger.warning("status delivery failed: %s", error)


@worker_ready.connect(dispatch_uid="heltour.tournament.status")
def announce_worker_start(**kwargs) -> None:
    announce_start()
