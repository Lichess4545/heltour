from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from django.utils import timezone

from heltour.api_v2.selectors import uncached
from heltour.api_v2.tests.testutils import ApiV2TestCase, ShushedApiV2TestCase, grant
from heltour.tournament.models import (
    Alternate,
    AlternateAssignment,
    ApiKey,
    Player,
    PlayerAvailability,
    PlayerPairing,
    PlayerPresence,
    Round,
    SeasonPlayer,
    TeamPairing,
    TeamPlayerPairing,
)
from heltour.tournament.tests.testutils import (
    create_lone_pairing,
    create_team_pairing,
    createCommonLeagueData,
    get_player,
    get_round,
    get_season,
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


PLAYER_AVAILABILITY = "/api/v2/leagues/{}:setPlayerAvailability/"
LONE_AVAILABILITY = PLAYER_AVAILABILITY.format("loneleague")
UNAVAILABLE = {"player": "Player1", "available": False}


def availabilities() -> list[tuple[str, int, bool]]:
    rows = uncached(PlayerAvailability.objects.select_related("player", "round"))
    return [
        (row.player.lichess_username, row.round.number, row.is_available)
        for row in rows
    ]


class PlayerAvailabilityFixture(ApiV2TestCase):
    permission = "set_player_availability"

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        createCommonLeagueData()
        start_round("lone")

    def _set(
        self,
        api_key: ApiKey | None = None,
        league: str = "loneleague",
        **changes: str | int | bool,
    ) -> tuple[int, Any]:
        path = PLAYER_AVAILABILITY.format(league)
        return self.status_and_json_of(
            "POST", path, {**UNAVAILABLE, **changes}, api_key
        )


class PlayerAvailabilityTestCase(PlayerAvailabilityFixture):
    def test_when_no_round_is_given_the_first_unfinished_round_is_used(self) -> None:
        self.assertEqual(self._set(), (204, None))
        self.assertEqual(availabilities(), [("Player1", 1, False)])

    def test_when_a_round_is_given_it_is_used(self) -> None:
        self.assertEqual(self._set(season="loneseason", round=2), (204, None))
        self.assertEqual(availabilities(), [("Player1", 2, False)])

    def test_when_the_availability_changes_it_is_replaced(self) -> None:
        self._set()
        self.assertEqual(self._set(player="pLAYER1", available=True), (204, None))
        self.assertEqual(availabilities(), [("Player1", 1, True)])


class PlayerAvailabilityErrorTestCase(ShushedApiV2TestCase, PlayerAvailabilityFixture):
    def test_when_no_round_or_player_matches_nothing_is_found(self) -> None:
        Player.objects.create(lichess_username="Outsider")
        mismatches: list[dict[str, Any]] = [
            {"league": "unknown"},
            {"season": "unknown"},
            {"round": 99},
            {"player": "Unknown"},
            {"player": "Outsider"},
        ]
        for changes in mismatches:
            with self.subTest(changes=changes):
                self.assertEqual(self._set(**changes), (404, {"detail": "Not found."}))
        self.assertEqual(availabilities(), [])

    def test_when_the_round_is_over_the_availability_is_locked(self) -> None:
        Round.objects.filter(pk=get_round("lone", 1).pk).update(is_completed=True)
        self.assertEqual(self._set(round=1), (409, {"detail": "The round is over."}))
        self.assertEqual(availabilities(), [])

    def test_when_the_player_has_a_red_card_the_availability_is_locked(self) -> None:
        SeasonPlayer.objects.filter(player=get_player("Player1")).update(games_missed=2)
        self.assertEqual(self._set(), (409, {"detail": "The player has a red card."}))
        self.assertEqual(availabilities(), [])

    def test_when_the_player_has_a_scheduled_game_the_availability_is_locked(
        self,
    ) -> None:
        create_lone_pairing(
            get_round("lone", 1), "Player1", "Player2", scheduled_time=timezone.now()
        )
        detail = "The player has a scheduled game in the round."
        self.assertEqual(self._set(), (409, {"detail": detail}))
        self.assertNotIn(("Player1", 1, False), availabilities())

    def test_when_a_needed_field_is_missing_the_request_is_bad(self) -> None:
        for field in UNAVAILABLE:
            body = {key: value for key, value in UNAVAILABLE.items() if key != field}
            with self.subTest(missing=field):
                answer = self.status_and_json_of("POST", LONE_AVAILABILITY, body)
                self.assertEqual(answer, (400, {field: ["This field is required."]}))

    def test_when_a_form_omits_availability_the_request_is_bad(self) -> None:
        response = self.client.post(
            LONE_AVAILABILITY,
            urlencode({"player": "Player1"}),
            content_type="application/x-www-form-urlencoded",
            headers=self.authorization(),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"available": ["This field is required."]})
        self.assertEqual(availabilities(), [])

    def test_when_no_token_is_given_the_request_is_unauthorized(self) -> None:
        response = self.client.post(
            LONE_AVAILABILITY, UNAVAILABLE, content_type="application/json"
        )
        self.assertEqual(response.status_code, 401)

    def test_when_the_keys_groups_lack_the_permission_the_request_is_forbidden(
        self,
    ) -> None:
        recorder = ApiKey.objects.create(name="recorder")
        grant(recorder, "record_player_contact")
        self.assertEqual(self._set(recorder)[0], 403)
        self.assertEqual(availabilities(), [])


ALTERNATE_ASSIGNMENT = "/api/v2/leagues/{}:assignAlternate/"
TEAM_ASSIGNMENT = ALTERNATE_ASSIGNMENT.format("teamleague")
ASSIGNMENT = {"team": 1, "board": 1, "player": "Alternate1"}


def assignments() -> list[tuple[int, str, int, str]]:
    rows = uncached(
        AlternateAssignment.objects.select_related("round", "team", "player")
    )
    return [
        (
            row.round.number,
            row.team.name,
            row.board_number,
            row.player.lichess_username,
        )
        for row in rows
    ]


class AlternateAssignmentFixture(ApiV2TestCase):
    """Player1 and Player2 have boards 1 and 2 of Team 1."""

    permission = "assign_alternate"

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        createCommonLeagueData()
        create_team_pairing(start_round("team"), {}, {})
        alternate = Player.objects.create(lichess_username="Alternate1")
        Alternate.objects.create(
            season_player=SeasonPlayer.objects.create(
                season=get_season("team"), player=alternate
            ),
            board_number=1,
        )

    def _assign(
        self,
        api_key: ApiKey | None = None,
        league: str = "teamleague",
        **changes: str | int,
    ) -> tuple[int, Any]:
        path = ALTERNATE_ASSIGNMENT.format(league)
        return self.status_and_json_of("POST", path, {**ASSIGNMENT, **changes}, api_key)

    def _white_on_board_1(self) -> str:
        board = uncached(TeamPlayerPairing.objects.filter(board_number=1)).get()
        assert board.white is not None
        return board.white.lichess_username


class AlternateAssignmentTestCase(AlternateAssignmentFixture):
    def test_when_an_alternate_is_assigned_they_take_the_board_in_the_pairing(
        self,
    ) -> None:
        self.assertEqual(self._assign(player="aLTERNATE1"), (204, None))
        self.assertEqual(assignments(), [(1, "Team 1", 1, "Alternate1")])
        self.assertEqual(self._white_on_board_1(), "Alternate1")

    def test_when_a_round_is_given_it_is_used(self) -> None:
        self.assertEqual(self._assign(season="teamseason", round=2), (204, None))
        self.assertEqual(assignments(), [(2, "Team 1", 1, "Alternate1")])
        self.assertEqual(self._white_on_board_1(), "Player1")

    def test_when_a_member_of_a_lower_board_is_assigned_they_play_up(self) -> None:
        self.assertEqual(self._assign(player="Player2"), (204, None))
        self.assertEqual(self._white_on_board_1(), "Player2")

    def test_when_the_member_of_the_board_is_assigned_they_get_it_back(self) -> None:
        self._assign()
        self.assertEqual(self._assign(player="Player1"), (204, None))
        self.assertEqual(assignments(), [(1, "Team 1", 1, "Player1")])
        self.assertEqual(self._white_on_board_1(), "Player1")


class AlternateAssignmentErrorTestCase(
    ShushedApiV2TestCase, AlternateAssignmentFixture
):
    def _assert_nothing_is_assigned(self) -> None:
        self.assertEqual(assignments(), [])
        self.assertEqual(self._white_on_board_1(), "Player1")

    def test_when_no_round_team_or_player_matches_nothing_is_found(self) -> None:
        mismatches: list[dict[str, Any]] = [
            {"league": "unknown"},
            {"season": "unknown"},
            {"round": 99},
            {"team": 99},
            {"player": "Unknown"},
        ]
        for changes in mismatches:
            with self.subTest(changes=changes):
                answer = self._assign(**changes)
                self.assertEqual(answer, (404, {"detail": "Not found."}))
        self._assert_nothing_is_assigned()

    def test_when_a_team_member_is_assigned_to_board_zero_the_request_is_bad(
        self,
    ) -> None:
        status, errors = self._assign(player="Player2", board=0)
        self.assertEqual(status, 400)
        self.assertIn("board", errors)
        self._assert_nothing_is_assigned()

    def test_when_the_board_is_negative_the_request_is_bad(self) -> None:
        status, errors = self._assign(player="Player2", board=-1)
        self.assertEqual((status, list(errors)), (400, ["board"]))
        self._assert_nothing_is_assigned()

    def test_when_the_player_cannot_take_the_board_it_is_refused(self) -> None:
        refused: list[dict[str, Any]] = [
            {"board": 2},
            {"board": 2, "player": "Player1"},
            {"player": "Player3"},
        ]
        detail = "The player is not an alternate for the board."
        for changes in refused:
            with self.subTest(changes=changes):
                self.assertEqual(self._assign(**changes), (409, {"detail": detail}))
        self._assert_nothing_is_assigned()

    def test_when_the_round_is_over_the_assignment_is_refused(self) -> None:
        Round.objects.filter(pk=get_round("team", 1).pk).update(is_completed=True)
        self.assertEqual(self._assign(round=1), (409, {"detail": "The round is over."}))
        self._assert_nothing_is_assigned()

    def test_when_a_needed_field_is_missing_the_request_is_bad(self) -> None:
        for field in ASSIGNMENT:
            body = {key: value for key, value in ASSIGNMENT.items() if key != field}
            with self.subTest(missing=field):
                answer = self.status_and_json_of("POST", TEAM_ASSIGNMENT, body)
                self.assertEqual(answer, (400, {field: ["This field is required."]}))

    def test_when_no_token_is_given_the_request_is_unauthorized(self) -> None:
        response = self.client.post(
            TEAM_ASSIGNMENT, ASSIGNMENT, content_type="application/json"
        )
        self.assertEqual(response.status_code, 401)

    def test_when_the_keys_groups_lack_the_permission_the_request_is_forbidden(
        self,
    ) -> None:
        setter = ApiKey.objects.create(name="setter")
        grant(setter, "set_player_availability")
        self.assertEqual(self._assign(setter)[0], 403)
        self._assert_nothing_is_assigned()


PAIRING = "/api/v2/leagues/{}:amendPairing/"
LONE_PAIRING = PAIRING.format("loneleague")
PLAYERS = {"white": "Player1", "black": "Player2"}
SWAPPED: dict[str, Any] = {"white": "Player2", "black": "Player1"}
GAME = "https://lichess.org/game/abcd1234"
OTHER_GAME = "https://lichess.org/game/efgh5678"
SCHEDULED_AT = datetime(2026, 11, 2, 18, 30, tzinfo=UTC)
SCHEDULED_AT_MS = 1793644200000


class PairingUpdateFixture(ApiV2TestCase):
    permission = "update_pairing"
    pairing_id: int

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        createCommonLeagueData()
        cls.pairing_id = create_lone_pairing(
            start_round("lone"), "Player1", "Player2"
        ).pk

    def _update(
        self,
        api_key: ApiKey | None = None,
        league: str = "loneleague",
        **fields: str | int | bool,
    ) -> tuple[int, Any]:
        path = PAIRING.format(league)
        return self.status_and_json_of("POST", path, {**PLAYERS, **fields}, api_key)

    def _store(self, **fields: Any) -> None:
        PlayerPairing.objects.filter(pk=self.pairing_id).update(**fields)

    def _pairing(self) -> PlayerPairing:
        return uncached(PlayerPairing.objects.filter(pk=self.pairing_id)).get()

    def _answer(self, **changes: bool) -> dict[str, Any]:
        return {
            "id": self.pairing_id,
            "white": {"name": "Player1", "id": "player1"},
            "black": {"name": "Player2", "id": "player2"},
            "reversed": False,
            "gameLinkChanged": False,
            "resultChanged": False,
            **changes,
        }


class PairingUpdateTestCase(PairingUpdateFixture):
    def test_when_a_game_is_finished_its_link_and_result_are_stored(self) -> None:
        self.assertEqual(
            self._update(gameLink=f"{GAME}/black#12", result="1-0", strict=True),
            (200, self._answer(gameLinkChanged=True, resultChanged=True)),
        )
        pairing = self._pairing()
        self.assertEqual((pairing.game_link, pairing.result), (GAME, "1-0"))

    def test_when_a_game_is_scheduled_only_its_time_changes(self) -> None:
        self._store(game_link=GAME, result="1-0")
        self.assertEqual(
            self._update(season="loneseason", scheduledAt=SCHEDULED_AT_MS),
            (200, self._answer()),
        )
        pairing = self._pairing()
        self.assertEqual(pairing.scheduled_time, SCHEDULED_AT)
        self.assertEqual((pairing.game_link, pairing.result), (GAME, "1-0"))

    def test_when_a_player_confirms_only_their_confirmation_changes(self) -> None:
        self._store(scheduled_time=SCHEDULED_AT, black_confirmed=True)
        self.assertEqual(self._update(whiteConfirmed=True)[0], 200)
        pairing = self._pairing()
        self.assertTrue(pairing.white_confirmed and pairing.black_confirmed)
        self.assertEqual(self._update(blackConfirmed=False)[0], 200)
        self.assertFalse(self._pairing().black_confirmed)

    def test_when_a_form_omits_confirmations_both_are_kept(self) -> None:
        self._store(
            scheduled_time=SCHEDULED_AT, white_confirmed=True, black_confirmed=True
        )
        response = self.client.post(
            LONE_PAIRING,
            urlencode({**PLAYERS, "gameLink": GAME}),
            content_type="application/x-www-form-urlencoded",
            headers=self.authorization(),
        )
        self.assertEqual(response.status_code, 200)
        pairing = self._pairing()
        self.assertEqual(pairing.game_link, GAME)
        self.assertTrue(pairing.white_confirmed)
        self.assertTrue(pairing.black_confirmed)

    def test_when_the_time_changes_the_confirmations_are_removed(self) -> None:
        self._store(white_confirmed=True, black_confirmed=True)
        status, _ = self._update(scheduledAt=SCHEDULED_AT_MS, whiteConfirmed=True)
        self.assertEqual(status, 200)
        pairing = self._pairing()
        self.assertFalse(pairing.white_confirmed or pairing.black_confirmed)

    def test_when_the_colors_are_swapped_the_link_and_the_time_are_stored(
        self,
    ) -> None:
        self.assertEqual(
            self._update(**SWAPPED, gameLink=GAME, scheduledAt=SCHEDULED_AT_MS),
            (200, self._answer(reversed=True, gameLinkChanged=True)),
        )
        pairing = self._pairing()
        self.assertEqual(
            (pairing.game_link, pairing.scheduled_time), (GAME, SCHEDULED_AT)
        )

    def test_when_the_pairing_has_reversed_colors_the_swapped_result_is_stored(
        self,
    ) -> None:
        self._store(colors_reversed=True)
        self.assertEqual(
            self._update(**SWAPPED, result="1-0"),
            (200, self._answer(reversed=True, resultChanged=True)),
        )
        pairing = self._pairing()
        self.assertEqual((pairing.white_score(), pairing.black_score()), (0, 1))

    def test_when_the_pairing_has_reversed_colors_a_player_can_confirm(self) -> None:
        self._store(colors_reversed=True)
        self.assertEqual(self._update(whiteConfirmed=True), (200, self._answer()))
        self.assertTrue(self._pairing().white_confirmed)

    def test_when_the_request_is_not_strict_the_game_is_replaced_or_removed(
        self,
    ) -> None:
        self._store(game_link=GAME, result="1-0")
        for link, result in ((OTHER_GAME, "0-1"), ("", "")):
            with self.subTest(link=link):
                self.assertEqual(
                    self._update(gameLink=link, result=result),
                    (200, self._answer(gameLinkChanged=True, resultChanged=True)),
                )
                pairing = self._pairing()
                self.assertEqual((pairing.game_link, pairing.result), (link, result))

    def test_when_a_team_game_has_a_result_the_match_points_are_updated(self) -> None:
        match = create_team_pairing(start_round("team"), {}, {})
        status, _ = self._update(league="teamleague", black="Player3", result="1-0")
        self.assertEqual(status, 200)
        [updated] = uncached(TeamPairing.objects.filter(pk=match.pk))
        self.assertEqual((updated.white_points, updated.black_points), (1, 0))


class PairingUpdateErrorTestCase(ShushedApiV2TestCase, PairingUpdateFixture):
    def _assert_the_pairing_has(self, game_link: str, result: str) -> None:
        pairing = self._pairing()
        self.assertEqual((pairing.game_link, pairing.result), (game_link, result))

    def test_when_no_pairing_matches_nothing_is_found(self) -> None:
        mismatches: list[dict[str, Any]] = [
            {"league": "unknown"},
            {"season": "unknown"},
            {"black": "Player3"},
            {"strict": True, **SWAPPED},
        ]
        for changes in mismatches:
            with self.subTest(changes=changes):
                answer = self._update(result="1-0", **changes)
                self.assertEqual(answer, (404, {"detail": "Not found."}))
        self._assert_the_pairing_has("", "")

    def test_when_two_pairings_match_the_update_is_refused(self) -> None:
        create_lone_pairing(start_round("lone", 2), "Player1", "Player2")
        self.assertEqual(
            self._update(result="1-0"),
            (409, {"detail": "More than one pairing matches."}),
        )
        self._assert_the_pairing_has("", "")

    def test_when_the_colors_are_swapped_what_counts_for_one_player_is_refused(
        self,
    ) -> None:
        refused: list[dict[str, Any]] = [
            {"result": "1-0"},
            {"whiteConfirmed": True},
            {"blackConfirmed": False},
        ]
        detail = "The pairing has the colors the other way around."
        for fields in refused:
            with self.subTest(fields=fields):
                self.assertEqual(
                    self._update(**SWAPPED, gameLink=GAME, **fields),
                    (409, {"detail": detail}),
                )
        self._assert_the_pairing_has("", "")
        self.assertFalse(self._pairing().white_confirmed)

    def test_when_the_pairing_has_reversed_colors_the_result_is_refused(self) -> None:
        self._store(colors_reversed=True)
        self.assertEqual(
            self._update(result="1-0"),
            (409, {"detail": "The pairing has the colors the other way around."}),
        )
        self._assert_the_pairing_has("", "")

    def test_when_the_request_is_strict_the_game_is_not_replaced(self) -> None:
        self._store(game_link=GAME, result="1-0")
        self.assertEqual(
            self._update(strict=True, gameLink=OTHER_GAME),
            (409, {"detail": "The pairing has another game link."}),
        )
        self.assertEqual(
            self._update(strict=True, gameLink=GAME, result="0-1"),
            (409, {"detail": "The pairing has another result."}),
        )
        self._assert_the_pairing_has(GAME, "1-0")

    def test_when_the_request_is_strict_the_stored_game_is_accepted_again(
        self,
    ) -> None:
        self._store(game_link=GAME, result="1-0")
        self.assertEqual(
            self._update(strict=True, gameLink=GAME, result="1-0"),
            (200, self._answer()),
        )
        self._assert_the_pairing_has(GAME, "1-0")

    def test_when_a_field_is_invalid_the_request_is_bad(self) -> None:
        timestamp = "Enter a timestamp in milliseconds since the Unix epoch."
        invalid: list[tuple[str, Any, str]] = [
            ("gameLink", "https://example.com/abcd1234", "Enter the link of a lichess"),
            ("result", "2-0", '"2-0" is not a valid choice.'),
            ("scheduledAt", "2026-11-02T18:30:00Z", timestamp),
            ("scheduledAt", 10**18, timestamp),
            ("scheduledAt", True, timestamp),
            ("whiteConfirmed", "perhaps", "Must be a valid boolean."),
        ]
        for field, value, message in invalid:
            with self.subTest(field=field, value=value):
                status, errors = self._update(**{field: value})
                self.assertEqual((status, list(errors)), (400, [field]))
                self.assertIn(message, errors[field][0])

    def test_when_a_needed_field_is_missing_the_request_is_bad(self) -> None:
        for field in PLAYERS:
            body = {key: value for key, value in PLAYERS.items() if key != field}
            with self.subTest(missing=field):
                answer = self.status_and_json_of("POST", LONE_PAIRING, body)
                self.assertEqual(answer, (400, {field: ["This field is required."]}))

    def test_when_no_token_is_given_the_request_is_unauthorized(self) -> None:
        response = self.client.post(
            LONE_PAIRING, PLAYERS, content_type="application/json"
        )
        self.assertEqual(response.status_code, 401)

    def test_when_the_keys_groups_lack_the_permission_the_request_is_forbidden(
        self,
    ) -> None:
        setter = ApiKey.objects.create(name="setter")
        grant(setter, "set_player_availability")
        self.assertEqual(self._update(setter, result="1-0")[0], 403)
        self._assert_the_pairing_has("", "")
