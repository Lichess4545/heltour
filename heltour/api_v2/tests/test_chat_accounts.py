from typing import Any
from unittest.mock import ANY, MagicMock, patch

from django.test import override_settings

from heltour.api_v2.selectors import uncached
from heltour.api_v2.tests.testutils import ApiV2TestCase, ShushedApiV2TestCase, grant
from heltour.tournament.models import ApiKey, Player

ALICE = {"name": "Alice", "id": "alice"}
ALICES_CHAT_ACCOUNT = {**ALICE, "chatUserId": "8"}
NOT_A_ZULIP_USER_ID = {"chatUserId": ["Enter a Zulip user id."]}


def chat_account_path(lichess_username: str) -> str:
    return f"/api/v2/players/{lichess_username}/chat-account/"


def players_path(chat_user_id: str) -> str:
    return f"/api/v2/players/by-chat-user/{chat_user_id}/"


def chat_user_id_of(lichess_username: str) -> str:
    player = uncached(Player.objects.filter(lichess_username=lichess_username)).get()
    return player.slack_user_id


class ChatAccountFixture(ApiV2TestCase):
    permission = "link_chat_account"
    linked: MagicMock

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        Player.objects.create(lichess_username="Alice", slack_user_id="8")
        Player.objects.create(lichess_username="Bob")

    def setUp(self) -> None:
        super().setUp()
        self.enterContext(
            patch("heltour.tournament.signals.do_set_user_profile_field.send")
        )
        self.linked = self.enterContext(
            patch("heltour.tournament.signals.slack_account_linked.send")
        )

    def _read(self, lichess_username: str) -> tuple[int, Any]:
        return self.status_and_json_of("GET", chat_account_path(lichess_username))

    def _link(self, lichess_username: str, chat_user_id: str) -> tuple[int, Any]:
        return self.status_and_json_of(
            "PUT", chat_account_path(lichess_username), {"chatUserId": chat_user_id}
        )

    def _unlink(self, lichess_username: str, chat_user_id: str) -> tuple[int, Any]:
        return self.status_and_json_of(
            "DELETE", chat_account_path(lichess_username), {"chatUserId": chat_user_id}
        )


class ChatAccountTestCase(ChatAccountFixture):
    def test_when_the_player_has_a_chat_account_it_is_shown(self) -> None:
        self.assertEqual(self._read("Alice"), (200, ALICES_CHAT_ACCOUNT))

    def test_when_the_player_has_no_chat_account_it_is_left_out(self) -> None:
        self.assertEqual(self._read("Bob"), (200, {"name": "Bob", "id": "bob"}))

    def test_when_the_username_differs_in_case_the_player_is_shown_as_heltour_has_it(
        self,
    ) -> None:
        self.assertEqual(self._read("aLICE"), (200, ALICES_CHAT_ACCOUNT))

    def test_when_players_are_linked_to_a_chat_user_they_are_listed(self) -> None:
        Player.objects.create(lichess_username="AliceBlindfold", slack_user_id="8")
        self.assertEqual(
            self.get_json(players_path("8")),
            {"players": [ALICE, {"name": "AliceBlindfold", "id": "aliceblindfold"}]},
        )

    def test_when_no_player_is_linked_to_a_chat_user_none_are_listed(self) -> None:
        self.assertEqual(self.get_json(players_path("9")), {"players": []})

    def test_when_the_player_has_no_chat_account_it_is_linked(self) -> None:
        self.assertEqual(
            self._link("Bob", "9"),
            (200, {"name": "Bob", "id": "bob", "chatUserId": "9"}),
        )
        self.assertEqual(chat_user_id_of("Bob"), "9")
        self.linked.assert_called_once_with(
            sender=ANY, lichess_username="Bob", slack_user_id="9"
        )

    def test_when_the_player_has_this_chat_account_it_stays_linked(self) -> None:
        self.assertEqual(self._link("Alice", "8"), (200, ALICES_CHAT_ACCOUNT))
        self.assertEqual(chat_user_id_of("Alice"), "8")

    def test_when_the_player_is_unknown_it_is_created_and_linked(self) -> None:
        self.assertEqual(
            self._link("Carol", "9"),
            (200, {"name": "Carol", "id": "carol", "chatUserId": "9"}),
        )
        self.assertEqual(chat_user_id_of("Carol"), "9")

    def test_when_the_player_has_this_chat_account_it_is_unlinked(self) -> None:
        self.assertEqual(self._unlink("Alice", "8"), (204, None))
        self.assertEqual(chat_user_id_of("Alice"), "")

    def test_when_the_player_has_no_chat_account_unlinking_changes_nothing(
        self,
    ) -> None:
        self.assertEqual(self._unlink("Bob", "9"), (204, None))
        self.assertEqual(chat_user_id_of("Bob"), "")


class ChatAccountErrorTestCase(ShushedApiV2TestCase, ChatAccountFixture):
    def test_when_the_player_is_unknown_its_chat_account_is_not_found(self) -> None:
        self.assertEqual(self._read("Carol")[0], 404)

    def test_when_the_player_is_unknown_it_is_not_unlinked(self) -> None:
        self.assertEqual(self._unlink("Carol", "9")[0], 404)
        self.assertFalse(
            uncached(Player.objects.filter(lichess_username="Carol")).exists()
        )

    def test_when_the_player_has_another_chat_account_it_is_not_linked(self) -> None:
        self.assertEqual(self._link("Alice", "9"), (409, ALICES_CHAT_ACCOUNT))
        self.assertEqual(chat_user_id_of("Alice"), "8")
        self.linked.assert_not_called()

    def test_when_the_player_has_another_chat_account_it_is_not_unlinked(
        self,
    ) -> None:
        self.assertEqual(self._unlink("Alice", "9"), (409, ALICES_CHAT_ACCOUNT))
        self.assertEqual(chat_user_id_of("Alice"), "8")

    def test_when_no_chat_user_id_is_given_the_request_is_bad(self) -> None:
        for method in ("PUT", "DELETE"):
            with self.subTest(method=method):
                status, _ = self.status_and_json_of(method, chat_account_path("Bob"))
                self.assertEqual(status, 400)

    def test_when_no_token_is_given_the_request_is_unauthorized(self) -> None:
        for path in (chat_account_path("Alice"), players_path("8")):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

    def test_when_the_keys_groups_lack_the_permission_the_request_is_forbidden(
        self,
    ) -> None:
        finder = ApiKey.objects.create(name="finder")
        grant(finder, "find_player_by_email")
        requests = (
            ("GET", chat_account_path("Alice"), None),
            ("PUT", chat_account_path("Bob"), {"chatUserId": "9"}),
            ("DELETE", chat_account_path("Alice"), {"chatUserId": "8"}),
            ("GET", players_path("8"), None),
        )
        for method, path, body in requests:
            with self.subTest(method=method, path=path):
                status, _ = self.status_and_json_of(method, path, body, finder)
                self.assertEqual(status, 403)
        self.assertEqual(chat_user_id_of("Alice"), "8")
        self.assertEqual(chat_user_id_of("Bob"), "")


@override_settings(USE_CHATBACKEND="zulip")
class ZulipChatAccountTestCase(ChatAccountFixture):
    def test_when_the_chat_user_id_is_a_zulip_user_id_the_player_is_linked(
        self,
    ) -> None:
        self.assertEqual(
            self._link("Bob", "9"),
            (200, {"name": "Bob", "id": "bob", "chatUserId": "9"}),
        )


@override_settings(USE_CHATBACKEND="zulip")
class ZulipChatAccountErrorTestCase(ShushedApiV2TestCase, ChatAccountFixture):
    def test_when_the_chat_user_id_is_not_a_zulip_user_id_the_request_is_bad(
        self,
    ) -> None:
        for chat_user_id in ("U024BE7LH", "0", "-8", "08", "8.0"):
            answers = {
                "link": self._link("Bob", chat_user_id),
                "unlink": self._unlink("Alice", chat_user_id),
                "list": self.status_and_json_of("GET", players_path(chat_user_id)),
            }
            for request, answer in answers.items():
                with self.subTest(request=request, chat_user_id=chat_user_id):
                    self.assertEqual(answer, (400, NOT_A_ZULIP_USER_ID))
        self.assertEqual(chat_user_id_of("Alice"), "8")
        self.assertEqual(chat_user_id_of("Bob"), "")
        self.linked.assert_not_called()
