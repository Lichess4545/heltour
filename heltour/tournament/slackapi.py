from time import sleep

import requests
import reversion
import structlog
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from heltour.tournament.chat_client import ChatClient, SlackGroup, SlackUser
from heltour.tournament.metrics import mark_chat_error

logger = structlog.get_logger(__name__)


class SlackClient(ChatClient):
    def __init__(self, api_token: str) -> None:
        self.api_token = api_token

    def _get_slack_token(self):
        if not settings.SLACK_API_TOKEN:
            raise ImproperlyConfigured("SLACK_API_TOKEN is not set")
        return settings.SLACK_API_TOKEN

    def _get_slack_webhook(self):
        return settings.SLACK_WEBHOOK_URL or None

    def _get_slack_channel_builder_token(self):
        if not settings.SLACK_CHANNEL_BUILDER_TOKEN:
            raise ImproperlyConfigured("SLACK_CHANNEL_BUILDER_TOKEN is not set")
        return settings.SLACK_CHANNEL_BUILDER_TOKEN

    def _create_group(self, group_name: str):
        url = "https://slack.com/api/conversations.create"
        r = requests.post(
            url,
            params={"name": group_name, "is_private": "true"},
            headers={"Authorization": self._get_slack_channel_builder_token()},
        )
        json = r.json()
        if not json["ok"]:
            if json["error"] == "name_taken":
                raise self.ChatBackendError
            raise self.ChatBackendError(json["error"])
        g = json["channel"]
        return SlackGroup(g["id"], g["name"])

    def _invite_to_group(self, group_id: str, user_ids: list[str]):
        url = "https://slack.com/api/conversations.invite"
        r = requests.post(
            url,
            params={"channel": group_id, "users": ",".join(user_ids)},
            headers={"Authorization": self._get_slack_channel_builder_token()},
        )
        json = r.json()
        if not json["ok"]:
            raise self.ChatBackendError(json["error"])

    def _leave_group(self, group_id: str):
        url = "https://slack.com/api/conversations.leave"
        r = requests.get(
            url,
            params={"channel": group_id},
            headers={"Authorization": self._get_slack_channel_builder_token()},
        )
        json = r.json()
        if not json["ok"]:
            raise self.ChatBackendError(json["error"])

    def _set_group_topic(self, group_id: str, topic: str):
        url = "https://slack.com/api/conversations.setTopic"
        r = requests.post(
            url,
            params={"channel": group_id, "topic": topic},
            headers={"Authorization": self._get_slack_channel_builder_token()},
        )
        json = r.json()
        if not json["ok"]:
            raise self.ChatBackendError(json["error"])

    def bold(self, text: str) -> str:
        return f"*{text}*"

    def channellink(
        self,
        channel: str,
        channelprefix: str = "#",
        channelid: str = "",
        topic: str = "",
    ) -> str:
        if channelid:
            return f"<{channelprefix}{channelid}|{channel}>"
        else:
            return f"{channelprefix}{channel}"

    def chatbackend(self) -> str:
        return "Slack"

    def chatbackend_render(self) -> bool:
        return True

    def chatbackend_url(self) -> str:
        return settings.SLACK_URL

    def dm_link(self, usernames: list[str], userids: list[str], add_bot: bool) -> str:
        if add_bot:
            usernames.append(settings.SLACK_LISTENING_BOT)
        users = "@" + ",@".join(usernames)
        return f"{settings.SLACK_URL}/messages/{users}/"

    def inlinecode(self, text: str) -> str:
        return f"`{text}`"

    def italic(self, text: str) -> str:
        return f"_{text}_"

    def link(self, text: str, url: str) -> str:
        return f"<{url}|{text}>"

    def ping_mods(self) -> str:
        return f"@{settings.SLACK_LISTENING_BOT} summon mods"

    def userlink_ping(self, user: SlackUser) -> str:
        return f"<@{user.lichess_username}>"

    def userlink_silent(self, user: SlackUser) -> str:
        return self.userlink_ping(user)

    def channel_message(
        self, channel: str, text: str, topic: str = "(no topic)"
    ) -> None:
        url = self._get_slack_webhook()
        log = logger.bind(conversation=channel, message_length=len(text))
        if not url:
            # Not configured
            if settings.DEBUG:
                print(f"[{channel}]: {text}")
            log.error("Could not send slack message", reason="not configured")
            mark_chat_error()
            return
        r = requests.post(
            url, json={"text": f"forward to {channel}", "attachments": [{"text": text}]}
        )
        if r.text == "" or r.text == "ok":
            # OK
            log.info("Slack message sent")
        else:
            # Unexpected error
            log.about(response=r).error("Could not send slack message")
            mark_chat_error()

    def send_control_message(self, text: str) -> None:
        url = self._get_slack_webhook()
        log = logger.bind(message_length=len(text))
        if not url:
            # Not configured
            if settings.DEBUG:
                print("[control]: %s" % text)
            log.error("Could not send slack control message", reason="not configured")
            mark_chat_error()
            return
        r = requests.post(url, json={"text": text})
        if r.text == "" or r.text == "ok":
            # OK
            log.info("Slack control message sent")
        else:
            # Unexpected error
            log.about(response=r).error("Could not send slack control message")
            mark_chat_error()

    def direct_user_message(
        self, username: str, text: str, userid: str
    ) -> None:
        self.channel_message(channel=f"@{username}", text=text)

    def multiple_user_message(
        self, usernames: list[str], text: str, userids: list[str]
    ) -> None:
        self.channel_message(channel="+".join(f"@{u}" for u in usernames), text=text)

    def cb_create_team_channel(
        self,
        team,
        channel_name: str,
        user_ids: list[str],
        topic: str,
        intro_message: str,
    ) -> None:
        log = logger.bind(channel=channel_name, team_id=team.pk)
        try:
            group = self._create_group(channel_name)
            sleep(settings.SLEEP_UNIT)
        except self.ChatBackendError:
            log.error("Could not create slack team, name taken")
            mark_chat_error()
            return
        log = log.bind(slack_channel_id=group.id)
        channel_ref = "#%s" % group.name
        try:
            self._invite_to_group(group.id, user_ids)
        except self.ChatBackendError:
            log.exception("Could not invite users to channel", chat_user_ids=user_ids)
            mark_chat_error()
            sleep(settings.SLEEP_UNIT)
        try:
            self._invite_to_group(group.id, [settings.SLACK_LISTENING_BOT_ID])
            sleep(settings.SLEEP_UNIT)
        except self.ChatBackendError:
            log.exception("Could not invite the listening bot to channel")
            mark_chat_error()
        with reversion.create_revision():
            reversion.set_comment("Creating slack channel")
            team.slack_channel = group.id
            team.save()
        try:
            self._set_group_topic(group.id, topic)
            sleep(settings.SLEEP_UNIT)
        except self.ChatBackendError:
            log.exception("Failed to set topic for channel")
            mark_chat_error()
        try:
            self._leave_group(group.id)
            sleep(settings.SLEEP_UNIT)
        except self.ChatBackendError:
            log.exception("Failed to leave channel")
            mark_chat_error()
        try:
            self.channel_message(channel_ref, intro_message)
            sleep(settings.SLEEP_UNIT)
        except self.ChatBackendError:
            log.exception("Failed to sent intro message to channel")
            mark_chat_error()

    def get_user(self, user_id: str) -> SlackUser:
        url = "https://slack.com/api/users.info"
        r = requests.get(
            url, params={"user": user_id, "token": self._get_slack_token()}
        )
        json = r.json()
        if not json["ok"]:
            raise self.ChatBackendError(json["error"])
        m = json["user"]
        return SlackUser(
            m["id"],
            m["profile"].get("display_name"),
            m["profile"].get("email", ""),
            m.get("tz_offset"),
            "",
        )

    def get_user_list(self) -> list[SlackUser]:
        url = "https://slack.com/api/users.list"
        r = requests.get(url, params={"token": self._get_slack_token()})
        json = r.json()
        if not json["ok"]:
            raise self.ChatBackendError(json["error"])
        return [
            SlackUser(
                m["id"],
                m["profile"].get("display_name"),
                m["profile"].get("email", ""),
                m.get("tz_offset"),
                "",
            )
            for m in json["members"]
        ]

    def set_user(self, user_id: str, lichess_username: str) -> None:
        # not used on slack
        pass

    def invite_user(self, email: str) -> None:
        url = "https://slack.com/api/users.admin.invite"
        r = requests.get(url, params={"token": self._get_slack_token(), "email": email})
        json = r.json()
        if not json["ok"]:
            if json["error"] == "already_invited":
                raise self.InvitationFailedError
            if json["error"] == "already_in_team":
                raise self.InvitationFailedError
            raise self.InvitationFailedError(json["error"])
