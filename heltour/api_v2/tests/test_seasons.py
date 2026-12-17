from datetime import UTC, datetime

from heltour.api_v2.tests.testutils import (
    PublicApiV2TestCase,
    ShushedApiV2TestCase,
)
from heltour.tournament.models import League, Season
from heltour.tournament.tests.testutils import (
    createCommonLeagueData,
    get_league,
    get_season,
)


class SeasonsFixture(PublicApiV2TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()
        createCommonLeagueData()
        Season.objects.filter(pk=get_season("team").pk).update(
            start_date=datetime(2026, 11, 2, 18, 30, tzinfo=UTC), is_active=True
        )
        Season.objects.filter(pk=get_season("lone").pk).update(is_active=True)
        Season.objects.create(
            league=get_league("team"),
            name="Later Season",
            tag="laterseason",
            rounds=2,
            boards=4,
            start_date=datetime(2027, 1, 4, 18, 30, tzinfo=UTC),
            is_active=True,
        )
        Season.objects.create(
            league=get_league("team"),
            name="Inactive Season",
            tag="inactiveseason",
            rounds=2,
            start_date=datetime(2027, 3, 1, 18, 30, tzinfo=UTC),
        )
        League.objects.create(
            name="Empty League",
            tag="emptyleague",
            competitor_type="lone",
            rating_type="classical",
        )


class SeasonsTestCase(SeasonsFixture):
    def _names(self, league: str) -> list[str]:
        seasons = self.get_json(f"/api/v2/leagues/{league}/seasons/")["seasons"]
        return [season["name"] for season in seasons]

    def test_when_seasons_are_listed_they_are_the_active_league_seasons_newest_first(
        self,
    ) -> None:
        self.assertEqual(
            self.get_json("/api/v2/leagues/teamleague/seasons/"),
            {
                "seasons": [
                    {
                        "name": "leagues/teamleague/seasons/laterseason",
                        "tag": "laterseason",
                        "title": "Later Season",
                        "league": "teamleague",
                        "rounds": 2,
                        "boards": 4,
                        "startsAt": 1799087400000,
                        "completed": False,
                    },
                    {
                        "name": "leagues/teamleague/seasons/teamseason",
                        "tag": "teamseason",
                        "title": "Test Season",
                        "league": "teamleague",
                        "rounds": 3,
                        "boards": 2,
                        "startsAt": 1793644200000,
                        "completed": False,
                    },
                ]
            },
        )

    def test_when_the_league_is_a_wildcard_seasons_of_every_league_are_listed(
        self,
    ) -> None:
        self.assertCountEqual(
            self._names("-"),
            [
                "leagues/teamleague/seasons/laterseason",
                "leagues/teamleague/seasons/teamseason",
                "leagues/loneleague/seasons/loneseason",
            ],
        )

    def test_when_the_league_has_no_seasons_the_list_is_empty(self) -> None:
        self.assertEqual(self._names("emptyleague"), [])

    def test_when_seasons_are_added_the_query_count_stays_the_same(self) -> None:
        with self.assertNumQueries(1):
            self.assertEqual(len(self._names("-")), 3)
        Season.objects.create(
            league=get_league("lone"),
            name="Another Season",
            tag="another",
            rounds=1,
            is_active=True,
        )
        with self.assertNumQueries(1):
            self.assertEqual(len(self._names("-")), 4)


class SeasonsErrorTestCase(ShushedApiV2TestCase, SeasonsFixture):
    def test_when_the_league_is_unknown_the_seasons_are_not_found(self) -> None:
        self.assertEqual(self.status_of("/api/v2/leagues/unknown/seasons/"), 404)


class SeasonTestCase(SeasonsFixture):
    def test_when_a_season_is_shown_it_has_its_name_and_schedule(self) -> None:
        self.assertEqual(
            self.get_json("/api/v2/leagues/teamleague/seasons/teamseason/"),
            {
                "name": "leagues/teamleague/seasons/teamseason",
                "tag": "teamseason",
                "title": "Test Season",
                "league": "teamleague",
                "rounds": 3,
                "boards": 2,
                "startsAt": 1793644200000,
                "completed": False,
            },
        )

    def test_when_a_lone_season_has_no_start_it_has_no_boards_or_start(self) -> None:
        season = self.get_json("/api/v2/leagues/loneleague/seasons/loneseason/")
        self.assertNotIn("boards", season)
        self.assertNotIn("startsAt", season)


class SeasonErrorTestCase(ShushedApiV2TestCase, SeasonsFixture):
    def test_when_the_season_is_unknown_it_is_not_found(self) -> None:
        path = "/api/v2/leagues/teamleague/seasons/unknown/"
        self.assertEqual(self.status_of(path), 404)

    def test_when_the_season_is_in_another_league_it_is_not_found(self) -> None:
        path = "/api/v2/leagues/loneleague/seasons/teamseason/"
        self.assertEqual(self.status_of(path), 404)
