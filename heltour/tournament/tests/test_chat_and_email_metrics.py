from unittest.mock import patch

import responses
from django.conf import settings
from django.core import mail
from django.test import SimpleTestCase, override_settings

from heltour.settings import integrations
from heltour.tournament.chat_client import ChatClient
from heltour.tournament.chat_notifier import Notifier
from heltour.tournament.slackapi import SlackClient
from heltour.tournament.tests.testutils import (FakeChatClient, MetricAssertions, ShushedLogs,
                                                free_port)
from heltour.tournament.zulipapi import ZulipClient

WEBHOOK = "https://hooks.example.com/heltour"
RATE_LIMITED = {"result": "error", "code": "RATE_LIMIT_HIT", "msg": "slow down", "retry-after": 0}


class UnreachableChatClient(FakeChatClient):
    def channel_message(self, channel, text, topic="(no topic)"):
        raise ChatClient.ChatBackendError("chat is down")


class FakeZulip:
    def __init__(self, *args, **kwargs):
        self.replies = []

    def register(self, **kwargs):
        return {"result": "success", "max_topic_length": 60, "max_message_length": 10000,
                "max_stream_name_length": 60, "max_stream_description_length": 1024,
                "custom_profile_fields": [{"id": 1, "name": "lichess account"}],
                "realm_user_groups": [{"id": 2, "name": "Captains4545"}]}

    def send_message(self, params):
        return self.replies.pop(0) if self.replies else {"result": "success"}


class FakeSMTP:
    def __init__(self, host, port, **kwargs):
        pass

    def sendmail(self, from_addr, to_addrs, msg):
        return {}

    def quit(self):
        pass


class ChatMetricsTest(MetricAssertions, SimpleTestCase):
    def test_a_chat_operation_is_counted_and_timed(self):
        labels = {"backend": settings.USE_CHATBACKEND, "operation": "channel_message"}
        with self.assertMetricChanges(
                ("heltour_chat_operations_total", labels, 1),
                ("heltour_chat_operation_duration_seconds_count", labels, 1),
                ("heltour_chat_errors_total", {"backend": settings.USE_CHATBACKEND}, 0)):
            Notifier(FakeChatClient()).channel_message("#general", "hello")

    def test_a_chat_operation_that_raises_is_counted_as_an_error_and_raised(self):
        with (self.assertMetricChanges(
                ("heltour_chat_errors_total", {"backend": settings.USE_CHATBACKEND}, 1)),
              self.assertRaises(ChatClient.ChatBackendError)):
            Notifier(UnreachableChatClient()).channel_message("#general", "hello")


class SwallowedChatFailureMetricsTest(ShushedLogs, MetricAssertions, SimpleTestCase):
    @override_settings(USE_CHATBACKEND="slack")
    def test_a_slack_message_that_is_not_delivered_is_counted_as_an_error(self):
        for name, webhook in (("webhook rejects it", WEBHOOK), ("no webhook configured", "")):
            with (self.subTest(name), override_settings(SLACK_WEBHOOK_URL=webhook),
                  responses.RequestsMock(assert_all_requests_are_fired=False) as slack,
                  self.assertMetricChanges(("heltour_chat_errors_total", {"backend": "slack"}, 1))):
                slack.add(responses.POST, WEBHOOK, body="invalid_payload")
                Notifier(SlackClient("token")).channel_message("#general", "hello")

    @override_settings(USE_CHATBACKEND="zulip")
    def test_zulip_rate_limits_are_counted_and_an_undelivered_message_is_an_error(self):
        cases = [
            ("retried and delivered", [RATE_LIMITED], 1, 0),
            ("retries run out", [RATE_LIMITED] * (settings.ZULIP_RETRIES + 1), 2, 1),
        ]
        for name, replies, rate_limited, errors in cases:
            with self.subTest(name), patch("heltour.tournament.zulipapi.Client", FakeZulip):
                zulip = ZulipClient("zuliprc")
                zulip.client.replies = list(replies)
                with self.assertMetricChanges(
                        ("heltour_zulip_rate_limited_total", {}, rate_limited),
                        ("heltour_chat_errors_total", {"backend": "zulip"}, errors)):
                    Notifier(zulip).channel_message("#general", "hello")


@override_settings(EMAIL_USE_TLS=False, EMAIL_USE_SSL=False, EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
class EmailMetricsTest(MetricAssertions, SimpleTestCase):
    def send_two_emails(self):
        return mail.send_mass_mail(
            [("subject", "body", "heltour@example.com", [to]) for to in ("a@x.org", "b@x.org")],
            connection=mail.get_connection(integrations.EMAIL_BACKEND))

    def test_sent_emails_are_counted(self):
        with (patch("django.core.mail.backends.smtp.smtplib.SMTP", FakeSMTP),
              self.assertMetricChanges(("heltour_emails_total", {"outcome": "sent"}, 2))):
            self.assertEqual(self.send_two_emails(), 2)

    def test_emails_the_mail_server_refuses_are_counted_as_errors_and_raised(self):
        with (override_settings(EMAIL_HOST="127.0.0.1", EMAIL_PORT=free_port()),
              self.assertMetricChanges(("heltour_emails_total", {"outcome": "error"}, 2)),
              self.assertRaises(OSError)):
            self.send_two_emails()
