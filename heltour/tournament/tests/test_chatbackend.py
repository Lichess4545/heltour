from contextlib import suppress
from unittest.mock import ANY, Mock, call, patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from heltour.tournament.chat_client import SlackGroup, SlackUser
from heltour.tournament.chatbackend import (
    ChatBackendError,
    bold,
    cb_create_team_channel,
    channel_message,
    channellink,
    chatbackend,
    chatbackend_render,
    chatbackend_url,
    direct_user_message,
    dm_link,
    get_user,
    get_user_list,
    inlinecode,
    invite_user,
    italic,
    link,
    multiple_user_message,
    ping_mods,
    send_control_message,
    set_user,
    userlink_ping,
    userlink_silent,
)
from heltour.tournament.slackapi import SlackClient
from heltour.tournament.tests.testutils import Shush, createCommonLeagueData, get_team
from heltour.tournament.zulipapi import (
    ZulipBackendError, ZulipClient, ZulipRateLimitHit
)


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=SlackClient(api_token="pretend_token"),
)
class SlackFormatTestCase(SimpleTestCase):
    def test_bold(self, sc):
        self.assertEqual(bold("some text"), "*some text*")

    def test_channellink(self, sc):
        self.assertEqual(
            channellink(
                channelprefix="#",
                channelid="someid",
                channel="testchannel",
                topic="tests",
            ),
            "<#someid|testchannel>",
        )
        self.assertEqual(
            channellink(channelid="someid", channel="testchannel", topic="tests"),
            "<#someid|testchannel>",
        )
        self.assertEqual(channellink(channel="testchannel"), "#testchannel")

    def test_chatbackend_str(self, sc):
        self.assertEqual(chatbackend(), "Slack")

    def test_chatbackend_render(self, sc):
        self.assertTrue(chatbackend_render())

    def test_chatbackend_url(self, sc):
        self.assertEqual(chatbackend_url(), "https://lichess4545.slack.com")

    def test_dm_link(self, sc):
        self.assertEqual(
            dm_link(
                usernames=["glbert", "lakinwecker"],
                userids=["U666", "U001"],
                add_bot=False,
            ),
            "https://lichess4545.slack.com/messages/@glbert,@lakinwecker/",
        )
        self.assertEqual(
            dm_link(
                usernames=["glbert", "lakinwecker"],
                userids=["U666", "U001"],
                add_bot=True,
            ),
            "https://lichess4545.slack.com/messages/@glbert,@lakinwecker,@chesster/",
        )

    def test_inlinecode(self, sc):
        self.assertEqual(inlinecode("some text"), "`some text`")

    def test_link(self, sc):
        self.assertEqual(
            link(text="Lichess4545", url="https://lichess4545.com"),
            "<https://lichess4545.com|Lichess4545>",
        )

    def test_ping_mods(self, sc):
        self.assertEqual(ping_mods(), "@chesster summon mods")

    def test_userlink_ping(self, sc):
        self.assertEqual(
            userlink_ping(SlackUser(lichess_username="Tranzoo")), "<@Tranzoo>"
        )

    def test_userlink_silent(self, sc):
        self.assertEqual(
            userlink_silent(SlackUser(lichess_username="lakinwecker")), "<@lakinwecker>"
        )

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_webhook",
        return_value="someurl",
    )
    @patch("requests.post")
    def test_channel_message(self, post, webhook, sc):
        post.return_value.text = "ok"
        with Shush():
            channel_message(channel="testchannel", text="testing")
        post.assert_called_with(
            "someurl",
            json={
                "text": "forward to testchannel",
                "attachments": [{"text": "testing"}],
            },
        )

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_webhook",
        return_value="someurl",
    )
    @patch("requests.post")
    def test_control_message(self, post, webhook, sc):
        post.return_value.text = "ok"
        with Shush():
            send_control_message(text="testing control messages")
        post.assert_called_with("someurl", json={"text": "testing control messages"})

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_webhook",
        return_value="someurl",
    )
    @patch("requests.post")
    def test_direct_user_message(self, post, webhook, sc):
        with Shush():
            direct_user_message(
                username="lakinwecker", userid="0001", text="testing direct messages"
            )
        post.assert_called_with(
            "someurl",
            json={
                "text": "forward to @lakinwecker",
                "attachments": [{"text": "testing direct messages"}],
            },
        )

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_webhook",
        return_value="someurl",
    )
    @patch("requests.post")
    def test_multiple_user_message(self, post, webhook, sc):
        with Shush():
            multiple_user_message(
                usernames=["lakinwecker", "chesster"],
                userids=["0001", "0002"],
                text="testing direct messages to multiple users",
            )
        post.assert_called_with(
            "someurl",
            json={
                "text": "forward to @lakinwecker+@chesster",
                "attachments": [{"text": "testing direct messages to multiple users"}],
            },
        )

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_token",
        return_value="faketoken",
    )
    @patch("requests.get")
    def test_get_user(self, get, token, sc):
        get.return_value.json.return_value = {
            "ok": True,
            "user": {
                "id": "0002",
                "name": "glbert",
                "profile": {
                    "real_name": "gl bert",
                    "display_name": "glbert-disp",
                    "email": "example@fakeimail",
                },
                "tz_offset": "0",
            },
        }
        result = get_user(user_id="0002")
        token.assert_called_once()
        get.assert_called_once_with(
            "https://slack.com/api/users.info",
            params={"user": "0002", "token": "faketoken"},
        )
        self.assertEqual(
            result,
            SlackUser(
                id="0002",
                display_name="glbert-disp",
                email="example@fakeimail",
                tz_offset="0",
                lichess_username="",
            ),
        )

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_token",
        return_value="faketoken",
    )
    @patch("requests.get")
    def test_get_user_list(self, get, token, sc):
        get.return_value.json.return_value = {
            "ok": True,
            "members": [
                {
                    "id": "0001",
                    "name": "lakinwecker",
                    "profile": {
                        "real_name": "lakin wecker",
                        "display_name": "lakin-disp",
                        "email": "lakinwecker@example.com",
                    },
                    "tz_offset": "-6",
                },
                {
                    "id": "0002",
                    "name": "glbert",
                    "profile": {
                        "real_name": "gl bert",
                        "display_name": "glbert-disp",
                        "email": "example@fakeimail",
                    },
                    "tz_offset": "0",
                },
            ],
        }
        result = get_user_list()
        token.assert_called_once()
        get.assert_called_once_with(
            "https://slack.com/api/users.list",
            params={"token": "faketoken"},
        )
        self.assertEqual(
            result,
            [
                SlackUser(
                    id="0001",
                    display_name="lakin-disp",
                    email="lakinwecker@example.com",
                    tz_offset="-6",
                    lichess_username="",
                ),
                SlackUser(
                    id="0002",
                    display_name="glbert-disp",
                    email="example@fakeimail",
                    tz_offset="0",
                    lichess_username="",
                ),
            ],
        )

    @patch(
        "heltour.tournament.slackapi.SlackClient._get_slack_token",
        return_value="faketoken",
    )
    @patch("requests.get")
    def test_inivite_user(self, get, token, sc):
        get.return_value.json.return_value = {
            "ok": True,
        }
        invite_user("sgis@glbert.com")
        token.assert_called_once()
        get.assert_called_once_with(
            "https://slack.com/api/users.admin.invite",
            params={"token": "faketoken", "email": "sgis@glbert.com"},
        )


@override_settings(USE_CHATBACKEND="slack", SLACK_API_TOKEN="pretend-token")
@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=SlackClient(api_token="pretend-token"),
)
class TeamChannelCreation(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.t = get_team("Team 1")

    @patch(
        "heltour.tournament.slackapi.SlackClient._create_group",
        return_value=SlackGroup("id1", "channelname"),
    )
    @patch("heltour.tournament.slackapi.SlackClient._invite_to_group")
    @patch("heltour.tournament.slackapi.SlackClient._set_group_topic")
    @patch("heltour.tournament.slackapi.SlackClient._leave_group")
    @patch("heltour.tournament.slackapi.SlackClient.channel_message")
    @patch("reversion.create_revision")
    @patch("reversion.set_comment")
    def test_slack_create_team_channels(
        self,
        r_comment,
        r_revision,
        send_message,
        leave_group,
        set_group_topic,
        invite_to_group,
        create_group,
        sc,
    ):
        cb_create_team_channel(
            team=self.t,
            channel_name="channelname",
            user_ids=["1", "2"],
            topic="channel topic",
            intro_message="welcome to your channel",
        )
        create_group.assert_called_once_with("channelname")
        invite_to_group.assert_has_calls(
            [call("id1", ["1", "2"]), call("id1", [settings.SLACK_LISTENING_BOT_ID])],
            any_order=True,
        )
        set_group_topic.assert_called_once_with("id1", "channel topic")
        leave_group.assert_called_once()
        send_message.assert_called_once_with("#channelname", "welcome to your channel")
        self.assertEqual("id1", get_team("Team 1").slack_channel)


## Zulip Tests
class FakeZulipClient(ZulipClient):
    def __init__(self):
        self.client = Mock()
        self.max_topic_length = 100
        self.max_message_length = 1000
        self.max_stream_name_length = 100
        self.max_stream_description_length = 1000
        self.lichess_custom_field_id = 125
        self.captains_group_id = 250
        self.client.send_message.return_value = {"result": "success"}
        self.client.get_user_by_id.return_value = {
            "result": "success",
            "user": {
                "user_id": 2,
                "timezone": "MST",
                "delivery_email": "no@fakeimail",
                "full_name": "glbert",
                "profile_data": {
                    str(self.lichess_custom_field_id): {"value": "blind_gilbert"}
                },
            },
        }
        self.client.get_members.return_value = {
            "result": "success",
            "members": [
                {
                    "user_id": 1,
                    "timezone": "UTC",
                    "delivery_email": "lakinwecker@example.com",
                    "full_name": "lakinwecker",
                    "profile_data": {
                        str(self.lichess_custom_field_id): {"value": "lakin"}
                    },
                },
                {
                    "user_id": 2,
                    "timezone": "MST",
                    "delivery_email": "no@fakeimail",
                    "full_name": "glbert",
                    "profile_data": {
                        str(self.lichess_custom_field_id): {"value": "glbert"}
                    },
                },
            ],
        }


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=FakeZulipClient(),
)
class ZulipFormatTestCase(SimpleTestCase):
    def test_bold(self, nf):
        self.assertEqual(bold("some text"), "**some text**")

    def test_channellink(self, nf):
        self.assertEqual(
            channellink(
                channelprefix="#",
                channelid="someid",
                channel="testchannel",
                topic="tests",
            ),
            "#**testchannel>tests**",
        )
        self.assertEqual(
            channellink(channelid="someid", channel="testchannel", topic="tests"),
            "#**testchannel>tests**",
        )
        self.assertEqual(channellink(channel="testchannel"), "#**testchannel**")

    def test_chatbackend_str(self, nf):
        self.assertEqual(chatbackend(), "Zulip")

    def test_chatbackend_render(self, nf):
        self.assertTrue(chatbackend_render())

    def test_chatbackend_url(self, nf):
        self.assertEqual(chatbackend_url(), "https://lichess4545-test.zulipchat.com")

    def test_dm_link(self, nf):
        self.assertEqual(
            dm_link(
                usernames=["glbert", "lakinwecker"],
                userids=["U666", "U001"],
                add_bot=False,
            ),
            "https://lichess4545-test.zulipchat.com/#narrow/dm/U666,U001-group",
        )
        self.assertEqual(
            dm_link(
                usernames=["glbert", "lakinwecker"],
                userids=["U666", "U001"],
                add_bot=True,
            ),
            f"https://lichess4545-test.zulipchat.com/#narrow/dm/U666,U001,{settings.ZULIP_LISTENING_BOT}-group",
        )

    def test_inlinecode(self, nf):
        self.assertEqual(inlinecode("some text"), "`some text`")

    def test_italic(self, nf):
        self.assertEqual(italic("some text"), "*some text*")

    def test_link(self, nf):
        self.assertEqual(
            link(text="Lichess4545", url="https://lichess4545.com"),
            "[Lichess4545](https://lichess4545.com)",
        )

    def test_ping_mods(self, nf):
        self.assertEqual(ping_mods(), "@*mods4545*")

    def test_userlink_ping(self, nf):
        self.assertEqual(
            userlink_ping(SlackUser(lichess_username="Tranzoo")), "@**Tranzoo**"
        )
        self.assertEqual(
            userlink_ping(SlackUser(lichess_username="Tranzoo", id="1")), "@**|1**"
        )

    def test_userlink_silent(self, nf):
        self.assertEqual(
            userlink_silent(SlackUser(lichess_username="glbert")), "@_**glbert**"
        )
        self.assertEqual(
            userlink_silent(SlackUser(lichess_username="glbert", id="2")), "@_**|2**"
        )

    def test_channel_message(self, nf):
        with Shush():
            channel_message(channel="testchannel", text="testing")
        nf().client.send_message.assert_called_once_with(
            {
                "type": "channel",
                "to": "testchannel",
                "content": "testing",
                "topic": "(no topic)",
            }
        )

    def test_control_message(self, nf):
        with Shush():
            send_control_message(text="testing control messages")
        nf().client.send_message.assert_called_with(
            {
                "type": "channel",
                "to": "msg-forward",
                "content": "testing control messages",
                "topic": "control",
            }
        )

    def test_direct_user_message(self, nf):
        with Shush():
            direct_user_message(
                username="lakinwecker", userid="0001", text="testing direct messages"
            )
        nf().client.send_message.assert_called_with(
            {
                "type": "direct",
                "to": [1],
                "content": "testing direct messages",
            }
        )

    def test_multiple_user_message(self, nf):
        nf().client.reset_mock()
        with Shush():
            multiple_user_message(
                usernames=["lakinwecker", "glbert"],
                userids=["0001", "0002"],
                text="testing direct messages to multiple users",
            )
        nf().client.send_message.assert_called_once_with(
            {
                "type": "direct",
                "to": [1, 2, settings.ZULIP_LISTENING_BOT],
                "content": "testing direct messages to multiple users",
            }
        )

    def test_get_user(self, nf):
        result = get_user(user_id="0002")
        nf().client.get_user_by_id.assert_called_once_with(
            2, include_custom_profile_fields=True
        )
        self.assertEqual(
            result,
            SlackUser(
                id="2",
                display_name="glbert",
                email="no@fakeimail",
                tz_offset=-25200.0,
                lichess_username="blind_gilbert",
            ),
        )

    def test_get_user_list(self, nf):
        result = get_user_list()
        nf().client.get_members.assert_called_once_with(
            {"include_custom_profile_fields": True}
        )
        self.assertEqual(
            result,
            [
                SlackUser(
                    id="1",
                    display_name="lakinwecker",
                    email="lakinwecker@example.com",
                    tz_offset=None,
                    lichess_username="lakin",
                ),
                SlackUser(
                    id="2",
                    display_name="glbert",
                    email="no@fakeimail",
                    tz_offset=-25200.0,
                    lichess_username="glbert",
                ),
            ],
        )

    def test_set_user(self, nf):
        nf().client.update_user_by_id.return_value = {"result": "success"}
        set_user(user_id="2", lichess_username="glbert")
        nf().client.update_user_by_id.assert_called_once_with(
            2,
            profile_data=[{"id": nf().lichess_custom_field_id, "value": "glbert"}],
        )

    @patch("heltour.tournament.zulipapi.Client")
    def test_invite_user(self, client, nf):
        client.return_value.register.return_value = {
            "result": "success",
            "max_topic_length": 100,
            "max_message_length": 1000,
            "max_stream_name_length": 100,
            "max_stream_description_length": 1000,
        }
        client.return_value.call_endpoint.return_value = {
            "result": "success",
        }
        with Shush():
            invite_user("sgis@glbert.com")
        client.return_value.call_endpoint.assert_called_once_with(
            url="/invites",
            method="POST",
            request={
                "invitee_emails": "sgis@glbert.com",
                "invite_expires_in_minutes": 40320,
                "invite_as": 400,
                "stream_ids": [],
                "include_realm_default_subscriptions": "true",
                "notify_referrer_on_join": "false",
            },
        )

    @patch(
        "heltour.tournament.tests.test_chatbackend.FakeZulipClient._message",
        side_effect=ZulipBackendError("Fake Error"),
        autospec=True,
    )
    def test_send_message_error(self, nf, _m):
        # try that message sending functions catch an error returned by _message
        with Shush():
            channel_message(channel="#somechannel", text="test message")
            send_control_message(text="control message")
            direct_user_message(username="glbert", text="direct message", userid="5")
            multiple_user_message(
                usernames=["glbert", "lakin"],
                text="multiple user message",
                userids=["5", "1"],
            )
        self.assertEqual(_m.call_count, 4)


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=FakeZulipClient(),
)
class ZulipInviteFailureTestCase(SimpleTestCase):
    @override_settings(ZULIP_ERROR_LOGGING=True, ZULIP_ERROR_LOG="#msg-forward>ERROR")
    @patch("heltour.tournament.zulipapi.Client")
    def test_a_failed_invite_neither_logs_nor_posts_the_address(self, client, nf):
        client.return_value.call_endpoint.return_value = {
            "result": "error",
            "code": "INVITATION_FAILED",
            "msg": "We weren't able to invite anyone.",
            "errors": [["sgis@glbert.com", "Already has an account.", False]],
        }
        with (
            self.assertLogs("heltour.tournament.zulipapi", level="INFO") as captured,
            self.assertRaises(ChatBackendError),
        ):
            invite_user("sgis@glbert.com")
        logged = " ".join(
            f"{record.getMessage()} {record.__dict__}" for record in captured.records
        )
        self.assertNotIn("sgis@glbert.com", logged)
        nf().client.send_message.assert_called_once_with(
            {
                "type": "channel",
                "to": "msg-forward",
                "content": "Could not invite a user.\nError Code: INVITATION_FAILED",
                "topic": "ERROR",
            }
        )


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=FakeZulipClient(),
)
class ZulipTestRateLimit(SimpleTestCase):
    def test__message_rate_limit(self, nf) -> None:
        nf().client.send_message.return_value={
            "result": "ERROR",
            "code": "RATE_LIMIT_HIT",
            "msg": "error msg",
            "retry-after": 0,
        }
        with Shush(), suppress(ZulipRateLimitHit):
            nf()._message(
                channel="somechannel",
                channel_type="channel",
                text="test message",
            )
        exp_call = call(
            {
                "type": "channel",
                "to": "somechannel",
                "content": "test message",
                "topic": "(no topic)",
            }
        )
        nf().client.send_message.assert_has_calls([exp_call, exp_call])
        self.assertEqual(
            nf().client.send_message.call_count, settings.ZULIP_RETRIES + 1
        )


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=FakeZulipClient(),
)
class ZulipTeamChannelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.t1 = get_team("Team 1")

    def test_cb_create_team_channel(self, nf):
        nf().client.add_subscriptions.return_value = {"result": "success"}
        nf().client.get_stream_id.return_value = {
            "result": "success",
            "stream_id": "1337",
        }
        with Shush():
            cb_create_team_channel(
                team=self.t1,
                channel_name="S0_Team1",
                user_ids=["1", "2"],
                topic="Welcome!",
                intro_message="Welcome to the new season, Team1",
            )
        nf().client.add_subscriptions.assert_called_once_with(
            streams=[
                {
                    "name": "S0_Team1",
                    "description": "Welcome!",
                }
            ],
            principals=[1, 2, settings.ZULIP_LISTENING_BOT, settings.ZULIP_HELTOUR_BOT],
            invite_only=True,
            history_public_to_subscribers=False,
            can_add_subscribers_group={
                "direct_members": [
                    1,
                    2,
                    settings.ZULIP_LISTENING_BOT,
                    settings.ZULIP_HELTOUR_BOT,
                ],
                "direct_subgroups": [],
            },
            can_remove_subscribers_group={"direct_members": [], "direct_subgroups": []},
            can_administer_channel_group={
                "direct_members": [],
                "direct_subgroups": [nf().captains_group_id],
            },
        )
        nf().client.get_stream_id.assert_called_once_with("S0_Team1")
        nf().client.send_message.assert_called_once_with(
            {
                "type": "channel",
                "to": "S0_Team1",
                "content": "Welcome to the new season, Team1",
                "topic": "Welcome!",
            }
        )
        self.assertEqual("1337", get_team("Team 1").slack_channel)

    def test_cb_create_team_channel_errors(self, nf):
        nf().client.add_subscriptions.reset_mock()
        nf().client.add_subscriptions.return_value = {
            "result": "error", "code": "RATE_LIMIT_HIT", "msg": "msg", "retry-after": 0
        }
        with Shush(), suppress(ChatBackendError):
            cb_create_team_channel(
                team=self.t1,
                channel_name="S0_Team1",
                user_ids=["1", "2"],
                topic="Welcome!",
                intro_message="Welcome to the new season, Team1",
            )

        expected_call = call(
            streams=[{"name": "S0_Team1", "description": "Welcome!"}],
            principals=[1, 2, settings.ZULIP_LISTENING_BOT, settings.ZULIP_HELTOUR_BOT],
            invite_only=True,
            history_public_to_subscribers=False,
            can_add_subscribers_group={
                "direct_members": [
                    1, 2, settings.ZULIP_LISTENING_BOT, settings.ZULIP_HELTOUR_BOT
                ],
                "direct_subgroups": [],
            },
            can_remove_subscribers_group={"direct_members": [], "direct_subgroups": []},
            can_administer_channel_group={
                "direct_members": [], "direct_subgroups": [nf().captains_group_id]
            },
        )
        nf().client.add_subscriptions.assert_has_calls([expected_call, expected_call])
        self.assertEqual(
            nf().client.add_subscriptions.call_count, settings.ZULIP_RETRIES + 1
        )

    def test_cb_create_team_channel_missing_id(self, nf):
        nf().client.add_subscriptions.reset_mock()
        nf().client.add_subscriptions.return_value = {"result": "success"}
        nf().client.get_stream_id.return_value = {
            "result": "success",
            "stream_id": "1337",
        }
        with Shush():
            cb_create_team_channel(
                team=self.t1,
                channel_name="S0_Team1",
                user_ids=["", "1", "2"],
                topic="Welcome!",
                intro_message="Welcome to the new season, Team1",
            )
        nf().client.add_subscriptions.assert_called_once_with(
            streams=[{"name": "S0_Team1", "description": "Welcome!"}],
            principals=[1, 2, settings.ZULIP_LISTENING_BOT, settings.ZULIP_HELTOUR_BOT],
            invite_only=True,
            history_public_to_subscribers=False,
            can_add_subscribers_group={
                "direct_members": [
                    1, 2, settings.ZULIP_LISTENING_BOT, settings.ZULIP_HELTOUR_BOT
                ],
                "direct_subgroups": [],
            },
            can_remove_subscribers_group={"direct_members": [], "direct_subgroups": []},
            can_administer_channel_group={
                "direct_members": [], "direct_subgroups": [nf().captains_group_id]
            },
        )



@patch("heltour.tournament.zulipapi.Client", return_value=Mock(), autospec=True)
class ZulipClientInitTest(TestCase):
    def test_zulip_init(self, client):
        client.return_value.register.return_value = {
            "result": "success",
            "max_topic_length": 100,
            "max_message_length": 1000,
            "max_stream_name_length": 1,
            "max_stream_description_length": 10,
            "custom_profile_fields": [
                {"id": 5, "name": "something"},
                {"id": 8, "name": "lichess account"},
            ],
            "realm_user_groups": [
                {"id": 74408, "name": "mods4545"},
                {"id": 12391, "name": "Captains4545"},
            ],
        }
        test_client = ZulipClient(zulip_env="./data/zuliprc")
        client.assert_called_once_with(
            config_file="./data/zuliprc", client="ZulipHeltour"
        )
        self.assertEqual(test_client.max_stream_name_length, 1)
        self.assertEqual(test_client.max_stream_description_length, 10)
        self.assertEqual(test_client.max_topic_length, 100)
        self.assertEqual(test_client.max_message_length, 1000)
        self.assertEqual(test_client.lichess_custom_field_id, 8)
        self.assertEqual(test_client.captains_group_id, 12391)

    def test_zulip_init_missing_topic_length(self, client):
        client.return_value.register.return_value = {
            "result": "success",
            "max_message_length": 1000,
            "max_stream_name_length": 1,
            "max_stream_description_length": 10,
            "custom_profile_fields": [
                {"id": 5, "name": "something"},
                {"id": 8, "name": "lichess account"},
            ],
            "realm_user_groups": [
                {"id": 74408, "name": "mods4545"},
                {"id": 12391, "name": "Captains4545"},
            ],
        }
        with Shush(), self.assertRaises(ZulipBackendError) as e:
            ZulipClient(zulip_env="./data/zuliprc")
        self.assertEqual(str(e.exception), "Realm settings missing")

    def test_zulip_init_missing_custom_profile(self, client):
        client.return_value.register.return_value = {
            "result": "success",
            "max_topic_length": 100,
            "max_message_length": 1000,
            "max_stream_name_length": 1,
            "max_stream_description_length": 10,
            "realm_user_groups": [
                {"id": 74408, "name": "mods4545"},
                {"id": 12391, "name": "Captains4545"},
            ],
        }
        with Shush(), self.assertRaises(ZulipBackendError) as e:
            ZulipClient(zulip_env="./data/zuliprc")
        self.assertEqual(str(e.exception), "Custom profile fields settings missing")

    def test_zulip_init_lichess_account_field_missing(self, client):
        client.return_value.register.return_value = {
            "result": "success",
            "max_topic_length": 100,
            "max_message_length": 1000,
            "max_stream_name_length": 1,
            "max_stream_description_length": 10,
            "custom_profile_fields": [
                {"id": 5, "name": "something"},
                {"id": 8, "name": "something else"},
            ],
            "realm_user_groups": [
                {"id": 74408, "name": "mods4545"},
                {"id": 12391, "name": "Captains4545"},
            ],
        }
        with Shush(), self.assertRaises(ZulipBackendError) as e:
            ZulipClient(zulip_env="./data/zuliprc")
        self.assertEqual(
            str(e.exception), "Custom profile field 'lichess account' missing"
        )

    def test_zulip_init_missing_user_groups(self, client):
        client.return_value.register.return_value = {
            "result": "success",
            "max_topic_length": 100,
            "max_message_length": 1000,
            "max_stream_name_length": 1,
            "max_stream_description_length": 10,
            "custom_profile_fields": [
                {"id": 5, "name": "something"},
                {"id": 8, "name": "lichess account"},
            ],
        }
        with Shush(), self.assertRaises(ZulipBackendError) as e:
            ZulipClient(zulip_env="./data/zuliprc")
        self.assertEqual(str(e.exception), "User group settings missing")

    def test_zulip_init_missing_captains(self, client):
        client.return_value.register.return_value = {
            "result": "success",
            "max_topic_length": 100,
            "max_message_length": 1000,
            "max_stream_name_length": 1,
            "max_stream_description_length": 10,
            "custom_profile_fields": [
                {"id": 5, "name": "something"},
                {"id": 8, "name": "lichess account"},
            ],
            "realm_user_groups": [
                {"id": 74408, "name": "mods4545"},
                {"id": 12391, "name": "nocaptains"},
            ],
        }
        with Shush(), self.assertRaises(ZulipBackendError) as e:
            ZulipClient(zulip_env="./data/zuliprc")
        self.assertEqual(str(e.exception), "User Group 'Captains4545' missing")
