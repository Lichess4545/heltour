from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from heltour.api_v2.tests.testutils import (
    PublicApiV2TestCase,
    ShushedApiV2TestCase,
)
from heltour.tournament.models import (
    LonePlayerPairing,
    PlayerPairing,
    Round,
    Season,
    TeamPairing,
    TeamPlayerPairing,
)
from heltour.tournament.tests.testutils import (
    createCommonLeagueData,
    get_league,
    get_player,
    get_round,
    get_season,
    get_team,
)

EVERY_GAME = "/api/v2/leagues/-/seasons/-/games/"
TEAM_GAMES = "/api/v2/leagues/teamleague/seasons/teamseason/games/"
LONE_GAMES = "/api/v2/leagues/loneleague/seasons/loneseason/games/"


class GamesFixture(PublicApiV2TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        createCommonLeagueData()
        Season.objects.update(is_active=True)
        Round.objects.update(publish_pairings=True)

    def _team_game(
        self,
        game_id: str,
        board_number: int = 1,
        round_number: int = 1,
        white: str = "Player1",
        black: str = "Player3",
        **fields: Any,
    ) -> TeamPlayerPairing:
        match, _ = TeamPairing.objects.get_or_create(
            round=get_round("team", round_number),
            white_team=get_team("Team 1"),
            black_team=get_team("Team 2"),
            defaults={"pairing_order": 1},
        )
        board = TeamPlayerPairing.objects.create(
            team_pairing=match,
            board_number=board_number,
            white=get_player(white),
            black=get_player(black),
        )
        self._play(board, game_id, **fields)
        return board

    def _lone_game(
        self,
        game_id: str,
        round_number: int = 1,
        white: str = "Player1",
        black: str = "Player2",
        **fields: Any,
    ) -> LonePlayerPairing:
        pairing = LonePlayerPairing.objects.create(
            round=get_round("lone", round_number),
            white=get_player(white),
            black=get_player(black),
            pairing_order=1,
        )
        self._play(pairing, game_id, **fields)
        return pairing

    def _play(self, pairing: PlayerPairing, game_id: str, **fields: Any) -> None:
        stored = {"game_link": f"https://lichess.org/game/{game_id}", **fields}
        PlayerPairing.objects.filter(pk=pairing.pk).update(**stored)

    def _ids(self, path: str, **query: str) -> list[str]:
        return [game["id"] for game in self.get_json(path, **query)["games"]]


class GamesTestCase(GamesFixture):
    def test_when_team_games_are_listed_they_have_their_round_board_and_teams(
        self,
    ) -> None:
        self._team_game(
            "abcd1234",
            board_number=2,
            round_number=3,
            white="Player4",
            black="Player2",
            white_rating=1900,
            black_rating=1850,
            result="1/2-1/2",
            scheduled_time=datetime(2026, 11, 2, 18, 30, tzinfo=UTC),
        )
        self.assertEqual(
            self.get_json(TEAM_GAMES),
            {
                "games": [
                    {
                        "name": "leagues/teamleague/seasons/teamseason/games/abcd1234",
                        "id": "abcd1234",
                        "url": "https://lichess.org/game/abcd1234",
                        "league": "teamleague",
                        "season": "teamseason",
                        "round": 3,
                        "board": 2,
                        "scheduledAt": 1793644200000,
                        "players": {
                            "white": {
                                "user": {"name": "Player4", "id": "player4"},
                                "rating": 1900,
                                "team": {"number": 2, "name": "Team 2"},
                                "points": 0.5,
                            },
                            "black": {
                                "user": {"name": "Player2", "id": "player2"},
                                "rating": 1850,
                                "team": {"number": 1, "name": "Team 1"},
                                "points": 0.5,
                            },
                        },
                    }
                ]
            },
        )

    def test_when_lone_games_are_listed_they_have_no_board_or_teams(self) -> None:
        self._lone_game(
            "efgh5678", round_number=2, white_rating=1650, black_rating=1720
        )
        self.assertEqual(
            self.get_json(LONE_GAMES),
            {
                "games": [
                    {
                        "name": "leagues/loneleague/seasons/loneseason/games/efgh5678",
                        "id": "efgh5678",
                        "url": "https://lichess.org/game/efgh5678",
                        "league": "loneleague",
                        "season": "loneseason",
                        "round": 2,
                        "players": {
                            "white": {
                                "user": {"name": "Player1", "id": "player1"},
                                "rating": 1650,
                            },
                            "black": {
                                "user": {"name": "Player2", "id": "player2"},
                                "rating": 1720,
                            },
                        },
                    }
                ]
            },
        )

    def test_when_a_game_has_no_stored_ratings_its_players_have_no_rating(
        self,
    ) -> None:
        self._lone_game("efgh5678")
        [game] = self.get_json(LONE_GAMES)["games"]
        self.assertNotIn("rating", game["players"]["white"])
        self.assertNotIn("rating", game["players"]["black"])

    def test_when_a_game_was_forfeited_it_is_a_forfeit(self) -> None:
        self._lone_game("efgh5678", result="0F-1X")
        [game] = self.get_json(LONE_GAMES)["games"]
        self.assertIs(game["forfeit"], True)
        self.assertEqual(game["players"]["black"]["points"], 1)

    def test_when_a_game_link_has_no_game_id_the_pairing_is_not_listed(self) -> None:
        self._team_game("abcd1234", game_link="https://lichess.org/abcd1234")
        self._lone_game("efgh5678", game_link="https://example.org/game/efgh5678")
        self.assertEqual(self._ids(EVERY_GAME), [])

    def test_when_a_game_link_is_not_normalised_its_game_is_still_listed(self) -> None:
        self._lone_game(
            "efgh5678", game_link="http://en.lichess.org/game/efgh5678ijkl/black"
        )
        self.assertEqual(self._ids(LONE_GAMES), ["efgh5678"])

    def test_when_the_league_is_a_wildcard_the_season_still_narrows_the_games(
        self,
    ) -> None:
        self._team_game("teamgam1")
        self._lone_game("lonegam1")
        path = "/api/v2/leagues/-/seasons/loneseason/games/"
        self.assertEqual(self._ids(path), ["lonegam1"])

    def test_when_the_season_is_a_wildcard_the_league_still_narrows_the_games(
        self,
    ) -> None:
        self._team_game("teamgam1")
        self._lone_game("lonegam1")
        path = "/api/v2/leagues/teamleague/seasons/-/games/"
        self.assertEqual(self._ids(path), ["teamgam1"])

    def test_when_a_season_is_named_games_of_other_seasons_are_not_listed(
        self,
    ) -> None:
        Season.objects.create(
            league=get_league("team"),
            name="Empty Season",
            tag="empty",
            rounds=1,
            is_active=True,
        )
        self._team_game("teamgam1")
        path = "/api/v2/leagues/teamleague/seasons/empty/games/"
        self.assertEqual(self._ids(path), [])
        self.assertEqual(self._ids(TEAM_GAMES), ["teamgam1"])

    def test_when_a_round_is_unpublished_its_games_are_not_listed(self) -> None:
        Round.objects.filter(pk=get_round("team", 2).pk).update(publish_pairings=False)
        self._team_game("teamgam1")
        self._team_game("teamgam2", round_number=2)
        self.assertEqual(self._ids(EVERY_GAME), ["teamgam1"])

    def test_when_a_season_is_inactive_its_games_are_not_listed(self) -> None:
        Season.objects.filter(pk=get_season("lone").pk).update(is_active=False)
        self._team_game("teamgam1")
        self._lone_game("lonegam1")
        self.assertEqual(self._ids(EVERY_GAME), ["teamgam1"])


class GamesPaginationTestCase(GamesFixture):
    def _five_games(self) -> None:
        self._team_game("teamgam1")
        self._lone_game("lonegam1")
        self._team_game("teamgam2", board_number=2)
        self._lone_game("lonegam2", round_number=2)
        self._team_game("teamgam3", round_number=2)

    def _pages(self, path: str, page_size: str) -> list[list[str]]:
        pages = []
        query = {"pageSize": page_size}
        while True:
            page = self.get_json(path, **query)
            pages.append([game["id"] for game in page["games"]])
            if "nextPageToken" not in page:
                return pages
            query["pageToken"] = page["nextPageToken"]

    def test_when_pages_are_walked_every_game_is_listed_once_in_order(self) -> None:
        self._five_games()
        self.assertEqual(
            self._pages(EVERY_GAME, "2"),
            [["teamgam1", "lonegam1"], ["teamgam2", "lonegam2"], ["teamgam3"]],
        )

    def test_when_the_last_page_is_full_it_has_no_next_page_token(self) -> None:
        self._five_games()
        self.assertEqual(
            self._pages(EVERY_GAME, "5"),
            [["teamgam1", "lonegam1", "teamgam2", "lonegam2", "teamgam3"]],
        )

    def test_when_the_page_token_is_empty_the_first_page_is_listed(self) -> None:
        self._team_game("teamgam1")
        self.assertEqual(self._ids(EVERY_GAME, pageToken=""), ["teamgam1"])

    def test_when_no_page_size_is_given_the_default_page_size_is_used(self) -> None:
        self._five_games()
        with patch("heltour.api_v2.serializers.DEFAULT_PAGE_SIZE", 2):
            self.assertEqual(self._ids(EVERY_GAME), ["teamgam1", "lonegam1"])
            self.assertEqual(
                self._ids(EVERY_GAME, pageSize="0"), ["teamgam1", "lonegam1"]
            )

    def test_when_the_page_size_is_above_the_maximum_it_is_coerced(self) -> None:
        self._five_games()
        with patch("heltour.api_v2.serializers.MAX_PAGE_SIZE", 3):
            page = self.get_json(EVERY_GAME, pageSize="5000")
        self.assertEqual(
            [game["id"] for game in page["games"]],
            ["teamgam1", "lonegam1", "teamgam2"],
        )
        self.assertIn("nextPageToken", page)

    def test_when_team_games_are_added_the_query_count_stays_the_same(self) -> None:
        self._team_game("teamgam1")
        with self.assertNumQueries(3):
            self.assertEqual(len(self._ids(TEAM_GAMES)), 1)
        self._team_game("teamgam2", board_number=2)
        self._team_game("teamgam3", round_number=2, white="Player5", black="Player7")
        with self.assertNumQueries(3):
            self.assertEqual(len(self._ids(TEAM_GAMES)), 3)

    def test_when_lone_games_are_added_the_query_count_stays_the_same(self) -> None:
        self._lone_game("lonegam1")
        with self.assertNumQueries(3):
            self.assertEqual(len(self._ids(LONE_GAMES)), 1)
        self._lone_game("lonegam2", white="Player3", black="Player4")
        self._lone_game("lonegam3", round_number=2, white="Player5", black="Player6")
        with self.assertNumQueries(3):
            self.assertEqual(len(self._ids(LONE_GAMES)), 3)


class GamesErrorTestCase(ShushedApiV2TestCase, GamesFixture):
    def test_when_the_page_size_is_negative_the_request_is_bad(self) -> None:
        self.assertEqual(self.status_of(EVERY_GAME, pageSize="-1"), 400)

    def test_when_the_page_token_is_malformed_the_request_is_bad(self) -> None:
        self.assertEqual(self.status_of(EVERY_GAME, pageToken="!!!"), 400)
        self.assertEqual(self.status_of(EVERY_GAME, pageToken="bm90LWEtdG9rZW4"), 400)
        self.assertEqual(self.status_of(EVERY_GAME, pageToken="OTAyMTA"), 400)

    def test_when_the_page_token_is_of_another_list_the_request_is_bad(self) -> None:
        self._team_game("teamgam1")
        self._team_game("teamgam2", board_number=2)
        token = self.get_json(EVERY_GAME, pageSize="1")["nextPageToken"]
        self.assertEqual(self.status_of(EVERY_GAME, pageToken=token), 200)
        self.assertEqual(self.status_of(TEAM_GAMES, pageToken=token), 400)

    def test_when_the_league_is_unknown_the_games_are_not_found(self) -> None:
        path = "/api/v2/leagues/unknown/seasons/-/games/"
        self.assertEqual(self.status_of(path), 404)

    def test_when_the_season_is_unknown_the_games_are_not_found(self) -> None:
        path = "/api/v2/leagues/teamleague/seasons/unknown/games/"
        self.assertEqual(self.status_of(path), 404)
        self.assertEqual(
            self.status_of("/api/v2/leagues/-/seasons/unknown/games/"), 404
        )

    def test_when_the_season_is_inactive_its_games_are_not_found(self) -> None:
        Season.objects.filter(pk=get_season("lone").pk).update(is_active=False)
        self.assertEqual(self.status_of(LONE_GAMES), 404)

    def test_when_the_season_is_in_another_league_the_games_are_not_found(self) -> None:
        path = "/api/v2/leagues/loneleague/seasons/teamseason/games/"
        self.assertEqual(self.status_of(path), 404)


class GameTestCase(GamesFixture):
    def test_when_a_team_game_is_shown_it_has_its_round_board_and_teams(self) -> None:
        self._team_game("abcd1234", white_rating=1900, result="1-0")
        self.assertEqual(
            self.get_json(f"{TEAM_GAMES}abcd1234/"),
            {
                "name": "leagues/teamleague/seasons/teamseason/games/abcd1234",
                "id": "abcd1234",
                "url": "https://lichess.org/game/abcd1234",
                "league": "teamleague",
                "season": "teamseason",
                "round": 1,
                "board": 1,
                "players": {
                    "white": {
                        "user": {"name": "Player1", "id": "player1"},
                        "rating": 1900,
                        "team": {"number": 1, "name": "Team 1"},
                        "points": 1,
                    },
                    "black": {
                        "user": {"name": "Player3", "id": "player3"},
                        "team": {"number": 2, "name": "Team 2"},
                        "points": 0,
                    },
                },
            },
        )

    def test_when_a_lone_game_is_shown_it_is_the_game_with_that_id(self) -> None:
        self._lone_game("lonegam1")
        self._lone_game("lonegam2", round_number=2)
        game = self.get_json(f"{LONE_GAMES}lonegam2/")
        self.assertEqual(game["id"], "lonegam2")
        self.assertEqual(game["round"], 2)

    def test_when_a_game_link_is_not_normalised_its_game_is_still_shown(self) -> None:
        self._lone_game(
            "efgh5678", game_link="http://en.lichess.org/game/efgh5678ijkl/black"
        )
        self.assertEqual(self.get_json(f"{LONE_GAMES}efgh5678/")["id"], "efgh5678")


class GameErrorTestCase(ShushedApiV2TestCase, GamesFixture):
    def test_when_no_pairing_has_the_game_it_is_not_found(self) -> None:
        self._team_game("teamgam1")
        self.assertEqual(self.status_of(f"{TEAM_GAMES}unknown1/"), 404)

    def test_when_the_game_id_is_only_part_of_a_game_id_it_is_not_found(self) -> None:
        self._team_game("teamgam1")
        self.assertEqual(self.status_of(f"{TEAM_GAMES}teamgam/"), 404)

    def test_when_the_game_is_in_another_season_it_is_not_found(self) -> None:
        self._lone_game("lonegam1")
        self.assertEqual(self.status_of(f"{TEAM_GAMES}lonegam1/"), 404)

    def test_when_two_pairings_have_the_game_it_is_ambiguous(self) -> None:
        self._team_game("teamgam1")
        self._team_game("teamgam1", board_number=2)
        self.assertEqual(self.status_of(f"{TEAM_GAMES}teamgam1/"), 409)
