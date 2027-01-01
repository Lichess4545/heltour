from datetime import datetime, timedelta

from django.utils import timezone

from heltour.api_v2.selectors import uncached
from heltour.api_v2.tests.testutils import ApiV2TestCase, ShushedApiV2TestCase, grant
from heltour.tournament.models import ApiKey, PlayerPresence, Round
from heltour.tournament.tests.testutils import (
    create_lone_pairing,
    create_team_pairing,
    createCommonLeagueData,
    get_player,
    start_round,
)

PLAYER_CONTACT = "/api/v2/players:recordContact/"
CONTACT = {"sender": "Player1", "recipient": "Player2"}


def presences() -> list[PlayerPresence]:
    return list(uncached(PlayerPresence.objects.select_related("player", "round")))


class PlayerContactFixture(ApiV2TestCase):
    permission = "record_player_contact"
    round: Round

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        createCommonLeagueData()
        cls.round = start_round("lone")
        create_lone_pairing(cls.round, "Player1", "Player2")


class PlayerContactTestCase(PlayerContactFixture):
    def _updated(self, sender: str, recipient: str) -> int:
        body = {"sender": sender, "recipient": recipient}
        answer = self.post_json(PLAYER_CONTACT, body)
        self.assertEqual(set(answer), {"updated"})
        updated: int = answer["updated"]
        return updated

    def test_when_a_player_messages_their_opponent_the_sender_made_contact(
        self,
    ) -> None:
        self.assertEqual(self._updated("Player1", "Player2"), 1)
        [presence] = presences()
        self.assertEqual(presence.player, get_player("Player1"))
        self.assertEqual(presence.round, self.round)
        self.assertIsNotNone(presence.first_msg_time)
        self.assertEqual(presence.first_msg_time, presence.last_msg_time)

    def test_when_black_messages_white_black_made_contact(self) -> None:
        self.assertEqual(self._updated("Player2", "Player1"), 1)
        [presence] = presences()
        self.assertEqual(presence.player, get_player("Player2"))

    def test_when_the_usernames_differ_in_case_the_contact_is_recorded(self) -> None:
        self.assertEqual(self._updated("pLAYER1", "pLAYER2"), 1)

    def test_when_a_player_messages_again_the_first_time_is_kept(self) -> None:
        self._updated("Player1", "Player2")
        earlier: datetime = timezone.now() - timedelta(days=1)
        PlayerPresence.objects.update(first_msg_time=earlier, last_msg_time=earlier)
        self.assertEqual(self._updated("Player1", "Player2"), 1)
        [presence] = presences()
        self.assertEqual(presence.first_msg_time, earlier)
        assert presence.last_msg_time is not None
        self.assertGreater(presence.last_msg_time, earlier)

    def test_when_the_players_meet_in_two_leagues_both_pairings_are_updated(
        self,
    ) -> None:
        create_team_pairing(start_round("team"), {})
        create_lone_pairing(self.round, "Player1", "Player3")
        self.assertEqual(self._updated("Player1", "Player3"), 2)

    def test_when_the_players_are_not_opponents_nothing_is_recorded(self) -> None:
        for recipient in ("Player3", "Unknown"):
            with self.subTest(recipient=recipient):
                self.assertEqual(self._updated("Player1", recipient), 0)
        self.assertEqual(presences(), [])

    def test_when_the_round_is_completed_nothing_is_recorded(self) -> None:
        Round.objects.filter(pk=self.round.pk).update(is_completed=True)
        self.assertEqual(self._updated("Player1", "Player2"), 0)
        self.assertEqual(presences(), [])


class PlayerContactErrorTestCase(ShushedApiV2TestCase, PlayerContactFixture):
    def test_when_a_player_is_missing_or_blank_the_request_is_bad(self) -> None:
        for field in CONTACT:
            without = {key: value for key, value in CONTACT.items() if key != field}
            for body in (without, {**CONTACT, field: ""}):
                with self.subTest(body=body):
                    self.assertEqual(self.status_of_post(PLAYER_CONTACT, body), 400)
        self.assertEqual(presences(), [])

    def test_when_no_token_is_given_the_request_is_unauthorized(self) -> None:
        response = self.client.post(
            PLAYER_CONTACT, CONTACT, content_type="application/json"
        )
        self.assertEqual(response.status_code, 401)

    def test_when_the_keys_groups_lack_the_permission_the_request_is_forbidden(
        self,
    ) -> None:
        linker = ApiKey.objects.create(name="linker")
        grant(linker, "link_chat_account")
        self.assertEqual(self.status_of_post(PLAYER_CONTACT, CONTACT, linker), 403)
        self.assertEqual(presences(), [])
