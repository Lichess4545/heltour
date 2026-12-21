import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from heltour.tournament import signals, tasks
from heltour.tournament.alternates_manager import (alternate_accepted, alternate_declined,
                                                   do_alternate_search)
from heltour.tournament.automod import give_card, revoke_card
from heltour.tournament.models import (Alternate, AlternatesManagerSetting, OauthToken, Player,
                                       PlayerAvailability, PlayerPairing, Round, SeasonPlayer,
                                       TeamPlayerPairing)
from heltour.tournament.tests.testutils import (DisconnectSignal, FakeChat, FakeLichess,
                                                MetricAssertions, ShushedLogs,
                                                create_lone_pairing, create_reg,
                                                create_team_pairing, createCommonLeagueData,
                                                get_league, get_player, get_round, get_season,
                                                league_tag, start_round)

LONE = league_tag("lone")
TEAM = league_tag("team")


class PairingEventMetricsTest(MetricAssertions, TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.round = get_round("lone", round_number=1)
        cls.pairing = create_lone_pairing(cls.round, "Player1", "Player2")

    def change_pairing(self, before, after):
        PlayerPairing.objects.filter(pk=self.pairing.pk).update(**before)
        pairing = PlayerPairing.objects.get(pk=self.pairing.pk)
        for field, value in after.items():
            setattr(pairing, field, value)
        pairing.save()

    def test_a_result_is_counted_when_it_changes_to_a_value(self):
        cases = [
            ("", "1-0", {"league": LONE, "result": "1-0"}, 1),
            ("", "2-0", {"league": LONE, "result": "other"}, 1),
            ("1-0", "", {"league": LONE}, 0),
            ("0-1", "0-1", {"league": LONE}, 0),
        ]
        for before, after, labels, change in cases:
            with (self.subTest(before=before, after=after),
                  self.assertMetricChanges(("heltour_game_results_total", labels, change))):
                self.change_pairing({"result": before}, {"result": after})

    def test_a_scheduled_time_is_counted_when_it_changes_to_a_value(self):
        tomorrow = timezone.now() + timedelta(days=1)
        cases = [
            (None, tomorrow, 1),
            (tomorrow, tomorrow + timedelta(hours=1), 1),
            (tomorrow, None, 0),
            (tomorrow, tomorrow, 0),
        ]
        for before, after, change in cases:
            with (self.subTest(before=before, after=after),
                  self.assertMetricChanges(("heltour_games_scheduled_total", {"league": LONE}, change))):
                self.change_pairing({"scheduled_time": before}, {"scheduled_time": after})

    def test_a_result_on_a_pairing_without_a_round_is_counted_for_an_unknown_league(self):
        with self.assertMetricChanges(
                ("heltour_game_results_total", {"league": "unknown", "result": "1-0"}, 1)):
            pairing = PlayerPairing.objects.create(white=get_player("Player3"),
                                                   black=get_player("Player4"), result="1-0")
        self.assertEqual(PlayerPairing.objects.get(pk=pairing.pk).result, "1-0")

    def test_publishing_a_round_counts_its_pairings_as_published(self):
        round_ = Round.objects.get(pk=self.round.pk)
        round_.publish_pairings = True
        with (DisconnectSignal(signals.do_pairings_published, tasks.do_pairings_published,
                               sender=None, dispatch_uid="heltour.tournament.tasks"),
              self.assertMetricChanges(("heltour_pairings_published_total", {"league": LONE}, 1))):
            round_.save()


class RegistrationEventMetricsTest(MetricAssertions, FakeChat, TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.superuser = User.objects.create(username="superuser", is_superuser=True, is_staff=True)

    def test_a_registration_is_counted_when_created_and_when_approved_or_rejected_in_the_admin(self):
        self.client.force_login(user=self.superuser)
        for decision, event in (("approve", "approved"), ("reject", "rejected")):
            with (self.subTest(decision), self.assertMetricChanges(
                    ("heltour_registrations_total", {"league": LONE, "event": "created"}, 1),
                    ("heltour_registrations_total", {"league": LONE, "event": event}, 1))):
                reg = create_reg(get_season("lone"), f"{decision}player")
                self.client.post(reverse(f"admin:{decision}_registration", args=[reg.pk]),
                                 {"confirm": "yes"})


class AutomodEventMetricsTest(MetricAssertions, TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()

    def test_cards_given_and_revoked_are_counted_by_action(self):
        player, card = get_player("Player1"), "card_unresponsive"
        round1, round2 = get_round("lone", round_number=1), get_round("lone", round_number=2)
        steps = [
            ("yellow", lambda: give_card(round_=round1, player=player, type_=card)),
            ("red", lambda: give_card(round_=round2, player=player, type_=card)),
            ("revoke", lambda: revoke_card(round2, player, card)),
        ]
        for action, step in steps:
            with self.assertMetricChanges(
                    ("heltour_automod_actions_total", {"league": LONE, "action": action}, 1)):
                step()


class AlternateEventMetricsTest(ShushedLogs, MetricAssertions, FakeChat, TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(patch("heltour.tournament.alternates_manager.SLEEP_UNIT", 0))

    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.round = start_round("team")
        create_team_pairing(cls.round, {})
        PlayerAvailability.objects.create(player=get_player("Player1"), round=cls.round,
                                          is_available=False)
        AlternatesManagerSetting.objects.create(league=get_league("team"),
                                                contact_before_round_start=False)
        player = Player.objects.create(lichess_username="AltPlayer")
        season_player = SeasonPlayer.objects.create(season=get_season("team"), player=player)
        cls.alternate = Alternate.objects.create(season_player=season_player, board_number=1)

    def search(self):
        season = get_season("team")
        do_alternate_search(season=season, round_=self.round, board_number=1,
                            setting=season.alternates_manager_setting())

    def assertAlternateEvents(self, **changes):
        return self.assertMetricChanges(*[
            ("heltour_alternate_events_total", {"league": TEAM, "event": event}, change)
            for event, change in changes.items()])

    def test_a_search_counts_its_start_the_contact_and_the_acceptance(self):
        with self.assertAlternateEvents(search_started=1, contacted=1):
            self.search()
        with self.assertAlternateEvents(accepted=1):
            alternate_accepted(Alternate.objects.get(pk=self.alternate.pk))

    def test_a_search_counts_the_decline_and_running_out_of_alternates(self):
        self.search()
        with self.assertAlternateEvents(declined=1):
            alternate_declined(Alternate.objects.get(pk=self.alternate.pk))
        with self.assertAlternateEvents(all_contacted=1):
            self.search()


class StartGamesEventMetricsTest(ShushedLogs, MetricAssertions, FakeChat, TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        confirmed = {"white_confirmed": True, "black_confirmed": True}
        create_team_pairing(start_round("team"), confirmed, confirmed)
        TeamPlayerPairing.objects.update(scheduled_time=timezone.now() + timedelta(minutes=5))
        setting = get_league("team").get_leaguesetting()
        setting.start_games = True
        setting.save()
        for name in ("Player1", "Player2", "Player3", "Player4"):
            token = OauthToken.objects.create(access_token=f"token{name}",
                                              expires=timezone.now() + timedelta(minutes=10))
            Player.objects.filter(lichess_username=name).update(oauth_token=token)

    def test_started_games_and_a_token_lichess_rejects_are_counted(self):
        started = {"games": [{"id": "game1", "white": "player1", "black": "player3"}]}
        with FakeLichess() as lichess:
            lichess.worker_replies("api/bulk-pairing",
                                   'CLIENT-ERROR: [400] {"tokens": ["tokenPlayer4"]}',
                                   json.dumps(started))
            with self.assertMetricChanges(("heltour_games_started_total", {"league": TEAM}, 1),
                                          ("heltour_oauth_tokens_expired_total", {}, 1)):
                tasks.start_games.apply()
