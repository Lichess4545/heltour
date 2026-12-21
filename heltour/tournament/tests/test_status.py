from datetime import UTC, datetime
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from heltour.tournament.chat_client import ChatClient
from heltour.tournament.status import announce_start
from heltour.tournament.tests.testutils import Shush

STARTED = datetime(2026, 12, 21, 23, 30, tzinfo=UTC)


def markdown_link(*, text, url):
    return f"[{text}]({url})"


@patch("heltour.tournament.status.timezone.now", return_value=STARTED)
@patch("heltour.tournament.status.link", side_effect=markdown_link)
@patch("heltour.tournament.status.channel_message")
class AnnounceStartTestCase(SimpleTestCase):
    @override_settings(STATUS_CHANNEL="#dev-website-and-bot", HELTOUR_VERSION="2.8.1")
    def test_posts_the_version_and_changelog_to_the_status_channel(
        self, channel_message, link, now
    ):
        announce_start()
        channel_message.assert_called_once_with(
            channel="#dev-website-and-bot",
            topic="heltour v2.8.1 2026-12-21",
            text=(
                ":rocket: heltour v2.8.1 started — [changelog]"
                "(https://github.com/Lichess4545/heltour/releases/tag/v2.8.1)"
            ),
        )

    @override_settings(STATUS_CHANNEL="#dev-website-and-bot", HELTOUR_VERSION="unknown")
    def test_leaves_out_the_changelog_for_an_unreleased_version(
        self, channel_message, link, now
    ):
        announce_start()
        channel_message.assert_called_once_with(
            channel="#dev-website-and-bot",
            topic="heltour unknown 2026-12-21",
            text=":rocket: heltour unknown started",
        )


@patch("heltour.tournament.status.timezone.now", return_value=STARTED)
@patch("heltour.tournament.status.link", side_effect=markdown_link)
@patch("heltour.tournament.status.channel_message")
class AnnounceStartLoggedTestCase(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(Shush())

    @override_settings(STATUS_CHANNEL="#dev-website-and-bot", HELTOUR_VERSION="2.8.1")
    def test_a_chat_error_does_not_stop_the_start(self, channel_message, link, now):
        channel_message.side_effect = ChatClient.ChatBackendError("zulip is down")
        announce_start()
        channel_message.assert_called_once()

    @override_settings(STATUS_CHANNEL="", HELTOUR_VERSION="2.8.1")
    def test_posts_nothing_without_a_status_channel(self, channel_message, link, now):
        announce_start()
        channel_message.assert_not_called()
        link.assert_not_called()
