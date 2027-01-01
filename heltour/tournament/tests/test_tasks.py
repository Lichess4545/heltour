import threading
from datetime import timedelta
from unittest.mock import ANY, call, patch

import responses
from django.contrib.auth.models import User
from django.db import DatabaseError, connection
from django.test import (
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    skipUnlessDBFeature,
)
from django.utils import timezone
from reversion.models import Version

from heltour.tournament.chat_client import SlackUser
from heltour.tournament.lichessapi import ApiClientError
from heltour.tournament.models import (
    Alternate,
    Broadcast,
    BroadcastRound,
    League,
    LonePlayerPairing,
    OauthToken,
    Player,
    Round,
    Season,
    SeasonPlayer,
    Team,
    TeamMember,
    TeamPairing,
    TeamPlayerPairing,
)
from heltour.tournament.tasks import (
    _create_broadcast_grouping,
    _create_or_update_broadcast,
    _create_or_update_broadcast_round,
    _create_team_string,
    _find_closest_rating,
    active_player_usernames,
    create_broadcast,
    create_broadcast_round,
    create_team_channel,
    create_teams,
    fetch_players_to_update,
    notify_slack_link,
    populate_historical_ratings,
    start_games,
    store_account_email,
    update_broadcast,
    update_broadcast_round,
    update_player_ratings,
    update_tv_state,
)
from heltour.tournament.tests.testutils import (
    FakeChatClient,
    Shush,
    create_reg,
    createCommonLeagueData,
    get_league,
    get_player,
    get_round,
    get_season,
)


class TestHelpers(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.playernames = ["Player" + str(i) for i in range(1, 9)]
        cls.s = get_season("team")
        cls.s.registration_open = True
        cls.s.save()
        cls.now = timezone.now()

    def test_username_helpers(self, *args):
        self.assertEqual(
            active_player_usernames(), self.playernames
        )  # names are Player1, ..., Player8

    def test_username_duplicates(self):
        SeasonPlayer.objects.create(
            season=get_season("team"), player=get_player("Player1")
        )
        self.assertEqual(SeasonPlayer.objects.all().count(), 9)
        self.assertEqual(
            active_player_usernames(), self.playernames
        )  # no duplicate names

    @patch("heltour.tournament.notify.link")
    @patch("heltour.tournament.notify.userlink_silent")
    @patch("django.utils.timezone.now")
    def test_fetch_players(self, now, ul_s, link):
        now.return_value = self.now
        create_reg(season=self.s, name="lakinwecker")
        # reg is not included as it was updated recently.
        self.assertEqual(fetch_players_to_update(), self.playernames)
        playerlist = []
        # create a number of older regs
        now.return_value = self.now - timedelta(hours=48)
        for counter in range(1, 30):
            create_reg(season=self.s, name=f"RegPlayer{counter}")
            playerlist.append(f"RegPlayer{counter}")
            now.return_value += timedelta(seconds=1)
        # set time back to now
        now.return_value = self.now
        self.assertEqual(fetch_players_to_update(), self.playernames + playerlist[0:3])
        # push some player to the front by changing the modified date
        now.return_value = self.now - timedelta(hours=72)
        ch_playername = "RegPlayer12"
        Player.objects.get(lichess_username=ch_playername).save()
        now.return_value = self.now
        self.assertEqual(
            fetch_players_to_update(),
            self.playernames + [ch_playername] + playerlist[0:2],
        )


class TestUpdateRatings(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.l960 = League.objects.create(
            name="c960 League",
            tag="960league",
            competitor_type="lone",
            rating_type="chess960",
        )

    @patch(
        "heltour.tournament.lichessapi.enumerate_user_metas",
        return_value=[
            {"id": "Player1", "perfs": {"classical": {"games": 25, "rating": 2200}}},
            {
                "id": "Player2",
                "perfs": {
                    "chess960": {"games": 12, "rating": 1000},
                    "classical": {"games": 10, "rating": 1800},
                },
            },
        ],
    )
    def test_update_ratings(self, *args):
        # updating player ratings writes to the log, disable that temporarily for nicer test output
        with Shush():
            update_player_ratings()
        tl = get_league("team")
        p2 = get_player("Player2")
        self.assertEqual(get_player("Player1").rating_for(league=tl), 2200)
        self.assertEqual(p2.rating_for(league=tl), 1800)
        self.assertEqual(p2.rating_for(league=self.l960), 1000)
        self.assertEqual(get_player("Player3").rating_for(league=tl), 0)


@patch("heltour.tournament.lichessapi.get_game_meta", autospec=True)
class TestHistoricalRatings(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.pairing = LonePlayerPairing.objects.create(
            round=get_round(league_type="lone", round_number=1),
            white=get_player("Player1"),
            black=get_player("Player2"),
            game_link="https://lichess.org/game/abcd1234",
            result="1-0",
            pairing_order=1,
        )

    def _game_meta(self, white, black):
        return {
            "players": {
                color: {
                    "user": {"name": name, "id": name.lower()},
                    "rating": rating,
                    "ratingDiff": diff,
                }
                for color, (name, rating, diff) in (("white", white), ("black", black))
            }
        }

    def _populated_ratings(self):
        populate_historical_ratings()
        pairing = LonePlayerPairing.objects.nocache().get(pk=self.pairing.pk)
        return pairing.white_rating, pairing.black_rating

    def test_ratings_when_colors_are_as_paired(self, get_game_meta):
        get_game_meta.return_value = self._game_meta(
            white=("Player1", 1500, -5), black=("Player2", 1900, 5)
        )
        self.assertEqual(self._populated_ratings(), (1500, 1900))

    def test_ratings_follow_the_players_when_colors_were_reversed(self, get_game_meta):
        # colors_reversed is not set: a moderator may only set it later on.
        get_game_meta.return_value = self._game_meta(
            white=("Player2", 1900, 5), black=("Player1", 1500, -5)
        )
        self.assertEqual(self._populated_ratings(), (1500, 1900))

    def test_reversed_colors_are_seen_when_one_player_was_renamed(self, get_game_meta):
        get_game_meta.return_value = self._game_meta(
            white=("Renamed", 1900, 5), black=("Player1", 1500, -5)
        )
        self.assertEqual(self._populated_ratings(), (1500, 1900))

    def test_colors_are_as_paired_when_no_player_is_recognized(self, get_game_meta):
        game_meta = self._game_meta(
            white=("Renamed", 1500, -5), black=("Player2", 1900, 5)
        )
        del game_meta["players"]["black"]["user"]
        get_game_meta.return_value = game_meta
        self.assertEqual(self._populated_ratings(), (1500, 1900))

    def test_closest_rating_follows_the_player_when_colors_were_reversed(
        self, get_game_meta
    ):
        get_game_meta.return_value = self._game_meta(
            white=("Player2", 1900, 5), black=("Player1", 1500, -5)
        )
        LonePlayerPairing.objects.filter(pk=self.pairing.pk).update(
            white_rating=1500, black_rating=1900
        )
        round_ = self.pairing.round
        Round.objects.filter(pk=round_.pk).update(end_date=timezone.now())
        date = timezone.now() + timedelta(days=1)
        for name, rating in (("Player1", 1495), ("Player2", 1905)):
            with self.subTest(name):
                self.assertEqual(
                    _find_closest_rating(get_player(name), date, round_.season), rating
                )


class TestUpdateTVState(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        r = get_round(league_type="lone", round_number=1)
        p1 = get_player("Player1")
        p2 = get_player("Player2")
        lpp = LonePlayerPairing.objects.create(
            round=r,
            white=p1,
            black=p2,
            game_link="fakelink",
            pairing_order=1,
        )
        cls.lpppk = lpp.pk

    @patch(
        "heltour.tournament.lichessapi.get_game_meta",
        return_value={
            "status": "stalemate",
            "moves": "d4 Nf6",
        },
        autospec=True,
    )
    @patch(
        "heltour.tournament.tasks.get_gameid_from_gamelink",
        return_value="fakeid",
        autospec=True,
    )
    @patch("heltour.tournament.lichessapi.add_watch")
    def test_stalemate(self, addwatch, gamelink, gamemeta):
        update_tv_state()
        gamemeta.assert_called_once_with("fakeid", priority=1, timeout=300)
        self.assertEqual("1/2-1/2", LonePlayerPairing.objects.get(pk=self.lpppk).result)
        addwatch.assert_not_called()

    @patch(
        "heltour.tournament.lichessapi.get_game_meta",
        return_value={
            "status": "insufficientMaterialClaim",
            "moves": "e4 c5 Nf3",
        },
        autospec=True,
    )
    @patch(
        "heltour.tournament.tasks.get_gameid_from_gamelink",
        return_value="fakeid",
        autospec=True,
    )
    @patch("heltour.tournament.lichessapi.add_watch")
    def test_insufficientmaterialclaim(self, addwatch, gamelink, gamemeta):
        update_tv_state()
        gamemeta.assert_called_once_with("fakeid", priority=1, timeout=300)
        self.assertEqual("1/2-1/2", LonePlayerPairing.objects.get(pk=self.lpppk).result)
        addwatch.assert_not_called()


@patch("heltour.tournament.notify.link", autospec=True)
@patch("heltour.tournament.notify.send_pairing_notification")
@patch("heltour.tournament.tasks.userlink_silent")
@patch("heltour.tournament.tasks.link")
@patch("heltour.tournament.lichessapi.add_watch", return_value=None)
class TestAutostartGames(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        team1 = Team.objects.get(number=1)
        team2 = Team.objects.get(number=2)
        Round.objects.filter(season__league__name="Team League", number=1).update(
            publish_pairings=True, start_date=timezone.now()
        )
        rd = get_round(league_type="team", round_number=1)
        rd.season.league.get_leaguesetting().start_games = True
        rd.season.league.get_leaguesetting().save()
        tp = TeamPairing.objects.create(
            white_team=team1, black_team=team2, round=rd, pairing_order=0
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp,
            board_number=1,
            white=team1.teammember_set.get(board_number=1).player,
            black=team2.teammember_set.get(board_number=1).player,
            white_confirmed=True,
            black_confirmed=False,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp,
            board_number=2,
            white=team2.teammember_set.get(board_number=2).player,
            black=team1.teammember_set.get(board_number=2).player,
            white_confirmed=True,
            black_confirmed=True,
        )
        TeamPlayerPairing.objects.filter(team_pairing=tp).update(
            scheduled_time=timezone.now() + timedelta(minutes=5)
        )
        o1 = OauthToken.objects.create(
            access_token="blah1", expires=timezone.now() + timedelta(minutes=10)
        )
        o2 = OauthToken.objects.create(
            access_token="blah2", expires=timezone.now() + timedelta(minutes=10)
        )
        o3 = OauthToken.objects.create(
            access_token="blah3", expires=timezone.now() + timedelta(minutes=10)
        )
        o4 = OauthToken.objects.create(
            access_token="blah4", expires=timezone.now() + timedelta(minutes=10)
        )
        Player.objects.filter(
            lichess_username=team1.teammember_set.get(
                board_number=1
            ).player.lichess_username
        ).update(oauth_token=o1)
        Player.objects.filter(
            lichess_username=team1.teammember_set.get(
                board_number=2
            ).player.lichess_username
        ).update(oauth_token=o2)
        Player.objects.filter(
            lichess_username=team2.teammember_set.get(
                board_number=1
            ).player.lichess_username
        ).update(oauth_token=o3)
        Player.objects.filter(
            lichess_username=team2.teammember_set.get(
                board_number=2
            ).player.lichess_username
        ).update(oauth_token=o4)

    @patch(
        "heltour.tournament.lichessapi.bulk_start_games",
        return_value={
            "id": "RVAcwgg7",
            "games": [{"id": "NKop9IyD", "black": "player2", "white": "player4"}],
        },
    )
    def test_start_game(self, *args):
        # start_games writes to the log, disable that temporarily for nicer test output
        with Shush():
            start_games()
        tpp2 = TeamPlayerPairing.objects.get(board_number=2)
        tpp1 = TeamPlayerPairing.objects.get(board_number=1)
        self.assertEqual(tpp2.game_link, "https://lichess.org/game/NKop9IyD")
        self.assertEqual(tpp1.game_link, "")

    @patch(
        "heltour.tournament.lichessapi.bulk_start_games",
        return_value={
            "id": "RVAcwgg7",
            "games": [
                {"id": "NKop9IyD", "black": "player2", "white": "player4"},
                {"id": "KT837Aut", "black": "player3", "white": "player1"},
            ],
        },
    )
    def test_start_games(self, *args):
        TeamPlayerPairing.objects.filter(board_number=1).update(black_confirmed=True)
        # start_games writes to the log, disable that temporarily for nicer test output
        with Shush():
            start_games()
        tpp2 = TeamPlayerPairing.objects.get(board_number=2)
        tpp1 = TeamPlayerPairing.objects.get(board_number=1)
        self.assertEqual(tpp2.game_link, "https://lichess.org/game/NKop9IyD")
        self.assertEqual(tpp1.game_link, "https://lichess.org/game/KT837Aut")

    @patch(
        "heltour.tournament.lichessapi.bulk_start_games",
        side_effect=[
            ApiClientError('{"tokens": ["blah2"]}'),
            {
                "id": "RVAcwgg7",
                "games": [{"id": "KT837Aut", "black": "player3", "white": "player1"}],
            },
        ],
    )
    def test_start_invalid_token(self, *args):
        TeamPlayerPairing.objects.filter(board_number=1).update(black_confirmed=True)
        # start_games writes to the log, disable that temporarily for nicer test output
        with Shush():
            start_games()
        tpp2 = TeamPlayerPairing.objects.get(board_number=2)
        tpp1 = TeamPlayerPairing.objects.get(board_number=1)
        # test that the tpp2 game link was not set
        self.assertEqual(tpp2.game_link, "")
        # test that the ttp1 game was set, that is a bad token pairing was removed and the remaining pairing still used
        self.assertEqual(tpp1.game_link, "https://lichess.org/game/KT837Aut")
        # test that the expiry of the bad token was set to a time in the past
        self.assertTrue(
            tpp2.black.oauth_token.expires < timezone.now() - timedelta(minutes=30)
        )


class TestTeamChannel(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.team_ids = Team.objects.all().order_by("pk").values("pk")

    @patch("heltour.tournament.tasks.cb_create_team_channel")
    @patch("heltour.tournament.tasks.ping_mods", return_value="@mods")
    @patch("heltour.tournament.tasks.inlinecode", return_value="`@mods_inline`")
    @patch("heltour.tournament.tasks.channellink", return_value="clink")
    @patch("heltour.tournament.tasks.link", return_value="link")
    def test_create_team_channel(
        self, link, clink, inline, pm, cb_ctc
    ):
        with Shush():
            create_team_channel(self.team_ids)
        topic = "Team Pairings: link | Team Calendar: link"
        intro = (
            "\nWelcome! This is your private team channel. "
            "Feel free to chat, study, discuss strategy, or whatever you like!\n"
            "You need to pick a team captain and a team name by ?.\n"
            "Once you've chosen (or if you need help with anything), "
            "contact one of the moderators using the command\n"
            "`@mods_inline` in clink (do not contact them directly.)\n"
            "\nHere are some useful links for your team:\n- link\n- link"
        )
        calls=[
            call(
                team=Team.objects.get(pk=self.team_ids[0]["pk"]),
                channel_name="team-1-steamseason",
                user_ids=["", ""],
                topic=topic,
                intro_message=intro,
            ),
            call(
                team=Team.objects.get(pk=self.team_ids[1]["pk"]),
                channel_name="team-2-steamseason",
                user_ids=["", ""],
                topic=topic,
                intro_message=intro,
            ),
            call(
                team=Team.objects.get(pk=self.team_ids[2]["pk"]),
                channel_name="team-3-steamseason",
                user_ids=["", ""],
                topic=topic,
                intro_message=intro,
            ),
            call(
                team=Team.objects.get(pk=self.team_ids[3]["pk"]),
                channel_name="team-4-steamseason",
                user_ids=["", ""],
                topic=topic,
                intro_message=intro,
            ),
        ]
        cb_ctc.assert_has_calls(calls=calls, any_order=True)


@patch("heltour.tournament.tasks.MAX_GAMES_LICHESS_BROADCAST", 2)
class TestBroadcasts(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData(team_count=6)
        League.objects.filter(name="Team League").update(time_control="10+10")
        cls.s = get_season(league_type="team")
        cls.s.create_broadcast = True
        cls.s.broadcast_title_override = "Amazing Broadcast Title"
        cls.s.save()
        Broadcast.objects.create(lichess_id="testslug1", season=cls.s, board_range_start=1)
        cls.bc2 = Broadcast.objects.create(
            lichess_id="testslug2", season=cls.s, board_range_start=3
        )
        cls.bc3 = Broadcast.objects.create(
            lichess_id="testslug3", season=cls.s, board_range_start=5
        )
        cls.r1 = get_round(league_type="team", round_number=1)
        cls.r1.start_date = timezone.now()
        cls.r1.save()
        cls.t1 = Team.objects.get(number=1)
        cls.t2 = Team.objects.get(number=2)

    def test_create_team_string(self):
        teamstring = _create_team_string(self.s)
        self.assertEqual(
            teamstring,
            "Team%201%3B%20Player1%0A"
            "Team%201%3B%20Player2%0A"
            "Team%202%3B%20Player3%0A"
            "Team%202%3B%20Player4%0A"
            "Team%203%3B%20Player5%0A"
            "Team%203%3B%20Player6%0A"
            "Team%204%3B%20Player7%0A"
            "Team%204%3B%20Player8%0A"
            "Team%205%3B%20Player9%0A"
            "Team%205%3B%20Player10%0A"
            "Team%206%3B%20Player11%0A"
            "Team%206%3B%20Player12",
        )

    def test_create_broadcast_grouping(self):
        bcs = Broadcast.objects.all()
        groupings = _create_broadcast_grouping(
            broadcasts=bcs, title="Testing the Title"
        )
        self.assertEqual(
            groupings,
            "Testing the Title\n"
            "testslug1\n"
            "testslug2\n"
            "testslug3",
        )

    @patch(
        "heltour.tournament.tasks._create_team_string",
        return_value="invalid_team_string",
        autospec=True,
    )
    @patch(
        "heltour.tournament.lichessapi.update_or_create_broadcast",
        return_value={"tour": {"id": "testid"}},
        autospec=True,
    )
    def test_create_or_update_broadcast(self, lichessapi, teamstring):
        broadcastid = _create_or_update_broadcast(season=self.s)
        teamstring.assert_called_once_with(season=self.s)
        lichessapi.assert_called_once_with(
            broadcast_id="",
            name="Amazing Broadcast Title Boards 1 to 2",
            nrounds=3,
            format_="Team Swiss",
            tc="10%2b10",
            teamTable=True,
            grouping="",
            teams="invalid_team_string",
            players="",
            infoplayers="",
            markdown="This is the broadcast for season teamseason of the Team League "
            "league, a classical tournament with a 10%2b10 time control played "
            "exclusively on lichess. For more information or to sign up, "
            "visit [our website](https://lichess4545.com).",
        )
        self.assertEqual(broadcastid, "testid")

    @patch(
        "heltour.tournament.lichessapi.update_or_create_broadcast_round",
        autospec=True,
        return_value={"round": {"id": "someroundid"}},
    )
    def test_create_or_update_broadcast_round(self, lichessapi):
        broadcast_round_id = _create_or_update_broadcast_round(self.r1, board_range_start=1)
        lichessapi.assert_called_once_with(
            broadcast_id="testslug1",
            broadcast_round_id="",
            round_number=1,
            game_links=[],
            startsAt=ANY,
        )
        self.assertEqual(broadcast_round_id, "someroundid")

    @patch(
        "heltour.tournament.lichessapi.update_or_create_broadcast_round",
        autospec=True,
        return_value={"round": {"id": "roundidbc3"}},
    )
    @patch(
        "heltour.tournament.models.get_gameid_from_gamelink",
        autospec=True,
        return_value="patchlink",
    )
    def test_update_broadcast_round(self, gamelink, lichessapi):
        BroadcastRound.objects.create(
            broadcast=self.bc3, round_id=self.r1, lichess_id="roundidbc3"
        )
        BroadcastRound.objects.create(
            broadcast=self.bc2, round_id=self.r1, lichess_id="roundidbc2"
        )

        team3 = Team.objects.get(number=3)
        team4 = Team.objects.get(number=4)
        team5 = Team.objects.get(number=5)
        team6 = Team.objects.get(number=6)
        tp1 = TeamPairing.objects.create(
            white_team=self.t1, black_team=self.t2, round=self.r1, pairing_order=1
        )
        tp2 = TeamPairing.objects.create(
            white_team=team3, black_team=team4, round=self.r1, pairing_order=2
        )
        tp3 = TeamPairing.objects.create(
            white_team=team5, black_team=team6, round=self.r1, pairing_order=3
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp1,
            board_number=1,
            white=self.t1.teammember_set.get(board_number=1).player,
            black=self.t2.teammember_set.get(board_number=1).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp1,
            board_number=2,
            white=self.t2.teammember_set.get(board_number=2).player,
            black=self.t1.teammember_set.get(board_number=2).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp2,
            board_number=1,
            white=team3.teammember_set.get(board_number=1).player,
            black=team4.teammember_set.get(board_number=1).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp2,
            board_number=2,
            white=team4.teammember_set.get(board_number=2).player,
            black=team3.teammember_set.get(board_number=2).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp3,
            board_number=1,
            white=team5.teammember_set.get(board_number=1).player,
            black=team6.teammember_set.get(board_number=1).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp3,
            board_number=2,
            white=team6.teammember_set.get(board_number=2).player,
            black=team5.teammember_set.get(board_number=2).player,
            game_link="https://lichess.org/fakelink",
        )
        broadcast_round_id2 = _create_or_update_broadcast_round(self.r1, board_range_start=3)
        self.assertEqual(broadcast_round_id2, "")
        self.assertFalse(
            TeamPlayerPairing.objects.get(team_pairing=tp3, board_number=2).broadcasted
        )
        broadcast_round_id3 = _create_or_update_broadcast_round(self.r1, board_range_start=5)
        lichessapi.assert_called_once_with(
            broadcast_id="",
            broadcast_round_id="roundidbc3",
            round_number=1,
            game_links=["patchlink"],
            startsAt=ANY,
        )
        self.assertEqual(broadcast_round_id3, "roundidbc3")
        self.assertTrue(
            TeamPlayerPairing.objects.get(team_pairing=tp3, board_number=2).broadcasted
        )

    @patch("heltour.tournament.tasks._create_or_update_broadcast_round")
    def test_update_broadcast_round_no_update(self, coubr):
        BroadcastRound.objects.create(
            broadcast=self.bc3, round_id=self.r1, lichess_id="roundidbc3"
        )
        tp1 = TeamPairing.objects.create(
            white_team=self.t1, black_team=self.t2, round=self.r1, pairing_order=1
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp1,
            board_number=1,
            white=self.t1.teammember_set.get(board_number=1).player,
            black=self.t2.teammember_set.get(board_number=1).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp1,
            board_number=2,
            white=self.t2.teammember_set.get(board_number=2).player,
            black=self.t1.teammember_set.get(board_number=2).player,
            game_link="fakelink",
            broadcasted=True,
        )
        with Shush():
            update_broadcast_round(round_id=self.r1.pk)
        coubr.assert_not_called()

    @patch("heltour.tournament.tasks._create_or_update_broadcast_round")
    def test_update_broadcast_round_update(self, coubr):
        BroadcastRound.objects.create(
            broadcast=self.bc3, round_id=self.r1, lichess_id="roundidbc3"
        )
        tp1 = TeamPairing.objects.create(
            white_team=self.t1, black_team=self.t2, round=self.r1, pairing_order=1
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp1,
            board_number=1,
            white=self.t1.teammember_set.get(board_number=1).player,
            black=self.t2.teammember_set.get(board_number=1).player,
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp1,
            board_number=2,
            white=self.t2.teammember_set.get(board_number=2).player,
            black=self.t1.teammember_set.get(board_number=2).player,
            game_link="fakelink",
        )
        with Shush():
            update_broadcast_round(round_id=self.r1.pk)
        # called only once since we only created one broadcast round for board 5+
        coubr.assert_called_once_with(round_=self.r1, board_range_start=5)

    @patch(
        "heltour.tournament.tasks._create_broadcast_grouping",
        return_value="patchgroup",
    )
    @patch(
        "heltour.tournament.tasks._create_or_update_broadcast_round",
        return_value="fakerdid",
    )
    def test_create_broadcast_round(self, coubr, cbg):
        with Shush():
            create_broadcast_round(round_id=self.r1.pk)
        coubr.assert_has_calls(
            calls=[
                call(round_=self.r1, board_range_start=1),
                call(round_=self.r1, board_range_start=3),
                call(round_=self.r1, board_range_start=5),
            ],
            any_order=True,
        )
        cbg.assert_called_once()

    @patch("heltour.tournament.tasks._create_or_update_broadcast")
    def test_update_broadcast(self, coub):
        with Shush():
            update_broadcast(season_id=self.s.pk)
        with Shush():
            update_broadcast(season_id=self.s.pk, board_range_start=5)
        coub.assert_has_calls(
            calls=[
                call(season=self.s, broadcast_id="testslug1", board_range_start=1),
                call(season=self.s, broadcast_id="testslug3", board_range_start=5),
            ]
        )

    @patch(
        "heltour.tournament.tasks._create_or_update_broadcast", return_value="bcslug"
    )
    def test_create_broadcast(self, coub):
        sl = get_season("lone")
        sl.create_broadcast = True
        sl.save()
        with Shush():
            create_broadcast(season_id=self.s.pk, board_range_start=1)
        coub.assert_not_called()
        with Shush():
            create_broadcast(season_id=sl.pk, board_range_start=1)
        coub.assert_called_with(season=sl, board_range_start=1)
        self.assertTrue(
            Broadcast.objects.filter(season=sl, board_range_start=1).exists()
        )
        with Shush():
            create_broadcast(season_id=sl.pk, board_range_start=3)
        coub.assert_called_with(season=sl, board_range_start=3)
        self.assertTrue(
            Broadcast.objects.filter(season=sl, board_range_start=3).exists()
        )
        self.assertEqual(
            Broadcast.objects.get(season=sl, board_range_start=3).lichess_id, "bcslug"
        )


class TestStoreAccountEmail(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.oauth_token = OauthToken.objects.create(
            access_token="1234",
            token_type="bearer",
            expires=timezone.now() + timedelta(days=1),
            account_username="testuser",
        )

    @responses.activate
    def test_stores_the_email_lichess_has_for_the_account(self):
        responses.add(
            responses.GET,
            "https://lichess.org/api/account/email",
            json={"email": "TestUser@Example.COM"},
            match=[responses.matchers.header_matcher({"Authorization": "Bearer 1234"})],
        )
        store_account_email(self.oauth_token.pk)
        self.oauth_token.refresh_from_db()
        self.assertEqual(self.oauth_token.account_email, "TestUser@Example.COM")

    @responses.activate
    def test_keeps_the_email_blank_when_lichess_refuses(self):
        responses.add(
            responses.GET, "https://lichess.org/api/account/email", status=403
        )
        with Shush():
            store_account_email(self.oauth_token.pk)
        self.oauth_token.refresh_from_db()
        self.assertEqual(self.oauth_token.account_email, "")


@patch("heltour.tournament.lichessapi.send_mail")
@patch("heltour.tournament.tasks.get_user")
@patch(
    "heltour.tournament.tasks.Player.get_or_create",
    return_value=Player(lichess_username="glbert", slack_user_id="12"),
)
class TestNotifyAccountLinked(SimpleTestCase):
    @patch("heltour.tournament.tasks.chatbackend", return_value="Zulip")
    def test_names_the_account_by_display_name_when_the_email_is_hidden(
        self, chatbackend, get_or_create, get_user, send_mail
    ):
        get_user.return_value = SlackUser(id="12", display_name="Gil Bert", email=None)
        notify_slack_link("glbert")
        get_user.assert_called_once_with("12")
        send_mail.assert_called_once_with(
            "glbert",
            "Zulip Account Linked",
            "Your lichess account has been successfully linked "
            'with the Zulip account "Gil Bert".',
        )

    @patch("heltour.tournament.tasks.chatbackend", return_value="Slack")
    def test_names_the_account_by_email_when_the_email_is_known(
        self, chatbackend, get_or_create, get_user, send_mail
    ):
        get_user.return_value = SlackUser(
            id="12", display_name="Gil Bert", email="gil@example.com"
        )
        notify_slack_link("glbert")
        send_mail.assert_called_once_with(
            "glbert",
            "Slack Account Linked",
            "Your lichess account has been successfully linked "
            'with the Slack account "gil@example.com".',
        )


# the following test is ~~shamelessly stolen from~~ partially inspired by
# https://github.com/django/django/blob/360ccd4bd89d8c2404d5d29bdc71a4a465c7e740/tests/select_for_update/tests.py
# and adapted for our own purposes.
class TestTeamCreationTask(TransactionTestCase):
    def setUp(self):
        createCommonLeagueData(create_player_profiles=True, team_count=10)
        self.s = get_season("team")
        counter = 0
        for p in Player.objects.all():
            with patch(
                "heltour.tournament.chatbackend.notifier", return_value=FakeChatClient()
            ):
                reg = create_reg(season=self.s, name=p.lichess_username)
            SeasonPlayer.objects.create(season=self.s, player=p, registration=reg)
            p.slack_user_id = str(counter)
            counter =+ 1
            p.save()
        self.s.is_active = True
        self.s.save()
        # We need another database connection in transaction to test that one
        # connection issuing a SELECT ... FOR UPDATE will block.
        self.new_connection = connection.copy()
        self.user, _ = User.objects.get_or_create(username="glbert")

    def tearDown(self):
        try:
            self.end_blocking_transaction()
        except (DatabaseError, AttributeError):
            pass
        self.new_connection.close()

    def start_blocking_transaction(self):
        self.new_connection.set_autocommit(False)
        # Start a blocking transaction. At some point,
        # end_blocking_transaction() should be called.
        self.cursor = self.new_connection.cursor()
        sql = "SELECT * FROM %(db_table)s %(for_update)s;" % {
            "db_table": Season._meta.db_table,
            "for_update": self.new_connection.ops.for_update_sql(nowait=True, no_key=True),
        }
        self.cursor.execute(sql, ())
        self.cursor.fetchone()

    def end_blocking_transaction(self):
        # Roll back the blocking transaction.
        self.cursor.close()
        self.new_connection.rollback()
        self.new_connection.set_autocommit(True)

    def run_create_teams(self):
        try:
            create_teams(self.s.pk, 1, 1, self.user.pk)
        finally:
            connection.close()

    @skipUnlessDBFeature("has_select_for_update")
    @skipUnlessDBFeature("supports_transactions")
    @patch("heltour.tournament.signals.notify_mods_team_creation_failed.send")
    @patch("heltour.tournament.tasks.logger.info")
    def test_create_teams_blocked(self, loggerinfo, sg, *args):
        # first, let's start the transaction in our thread.
        self.start_blocking_transaction()
        with Shush():
            thread = threading.Thread(target=self.run_create_teams)
            thread.start()
            thread.join()
        # check that we can still get season objects without select_for_update:
        self.assertEqual(Season.objects.filter(tag="teamseason").count(), 1)
        self.end_blocking_transaction()
        loggerinfo.assert_called_once_with(
            "Tried to start create_teams several times.", season_id=self.s.pk
        )
        sg.assert_called_once_with(
            sender=ANY, league=self.s.league, username=self.user.username, time=ANY
        )

    @skipUnlessDBFeature("has_select_for_update")
    @skipUnlessDBFeature("supports_transactions")
    @patch("heltour.tournament.signals.notify_mods_teams_created.send")
    def test_create_teams(self, sg, *args):
        create_teams(self.s.pk, .75, 1, self.user.pk)
        sg.assert_called_once_with(
            sender=ANY, league=self.s.league, username=self.user.username, time=ANY
        )
        self.assertEqual(Team.objects.all().count(), 8)
        self.assertEqual(TeamMember.objects.all().count(), 16)
        self.assertEqual(Alternate.objects.all().count(), 4)
        revisions = Version.objects.get_for_model(Team)
        self.assertEqual(revisions.count(), 8)
        self.assertEqual(revisions[0].revision.user, self.user)
