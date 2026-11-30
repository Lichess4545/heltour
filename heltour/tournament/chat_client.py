from collections import namedtuple

SlackUser = namedtuple(
    "SlackUser",
    [
        "id",
        "name_deprecated",
        "real_name",
        "display_name",
        "email",
        "tz_offset",
        "lichess_username",
    ],
)
SlackGroup = namedtuple("SlackGroup", ["id", "name"])


class ChatClient:
    class ChatBackendError(Exception):
        pass

    class InvitationFailedError(ChatBackendError):
        pass

    def bold(self, text: str) -> str:
        raise NotImplementedError

    def channellink(
        self,
        channel: str,
        channelprefix: str = "#",
        channelid: str = "",
        topic: str = "",
    ) -> str:
        raise NotImplementedError

    def chatbackend(self) -> str:
        raise NotImplementedError

    def chatbackend_render(self) -> bool:
        raise NotImplementedError

    def chatbackend_url(self) -> str:
        raise NotImplementedError

    def dm_link(self, usernames: list[str], userids: list[str], add_bot: bool) -> str:
        raise NotImplementedError

    def inlinecode(self, text: str) -> str:
        raise NotImplementedError

    def italic(self, text: str) -> str:
        raise NotImplementedError

    def link(self, text: str, url: str) -> str:
        raise NotImplementedError

    def ping_mods(self) -> str:
        raise NotImplementedError

    def userlink_ping(self, user: str) -> str:
        raise NotImplementedError

    def userlink_silent(self, user: str) -> str:
        raise NotImplementedError

    def channel_message(
        self, channel: str, text: str, topic: str = "(no topic)"
    ) -> None:
        raise NotImplementedError

    def send_control_message(self, text: str) -> None:
        raise NotImplementedError

    def direct_user_message(
        self, username: str, text: str, userid: str
    ) -> None:
        raise NotImplementedError

    def multiple_user_message(
        self, usernames: list[str], text: str, userids: list[str]
    ) -> None:
        raise NotImplementedError

    def cb_create_team_channel(
        self,
        team,
        channel_name: str,
        user_ids: list[str],
        topic: str,
        intro_message: str,
    ) -> None:
        raise NotImplementedError

    def get_user(self, user_id: str) -> SlackUser:
        raise NotImplementedError

    def get_user_list(self) -> list[SlackUser]:
        raise NotImplementedError

    def set_user(self, user_id: str, lichess_username: str) -> None:
        raise NotImplementedError

    def invite_user(self, email: str) -> None:
        raise NotImplementedError
