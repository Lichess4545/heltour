from datetime import timedelta
from unittest.mock import ANY, call, patch

from django.db.models.signals import post_save
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from heltour.tournament.chat_client import SlackUser
from heltour.tournament.models import (
    Alternate,
    AlternateAssignment,
    League,
    LeagueChannel,
    LeagueSetting,
    LonePlayerPairing,
    Player,
    PlayerAvailability,
    PlayerBye,
    PlayerLateRegistration,
    PlayerPairing,
    PlayerWithdrawal,
    Registration,
    SeasonPlayer,
    TeamPairing,
    TeamPlayerPairing,
    abs_url,
)
from heltour.tournament.notify import (
    _lichess_message,
    _message_multiple_users,
    _message_user,
    _notify_alternate_and_opponent,
    _offset_str,
    _send_notification,
    alternate_assigned,
    alternate_needed,
    alternate_search_all_contacted,
    alternate_search_failed,
    alternate_search_reminder,
    alternate_search_started,
    alternate_spots_filled,
    latereg_saved,
    notify_mods_no_result,
    notify_mods_pairings_published,
    notify_mods_pending_regs,
    notify_mods_round_start_done,
    notify_mods_unscheduled,
    notify_players_game_scheduled,
    notify_players_game_started,
    notify_players_game_time,
    notify_players_late_pairing,
    notify_players_round_start,
    pairing_forfeit_changed,
    pairings_generated,
    player_account_status_changed,
    registration_saved,
    send_bye_notification,
    send_pairing_notification,
    starting_round_transition,
    withdrawal_saved,
)
from heltour.tournament.tests.testutils import (
    DisconnectSignal,
    FakeChatClient,
    Shush,
    create_reg,
    createCommonLeagueData,
    get_league,
    get_player,
    get_round,
    get_season,
    get_team,
)


class UnderscoreFunctions(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.l = get_league("team")
        cls.l.enable_notifications = True
        cls.l.save()
        cls.lc = LeagueChannel.objects.create(
            league=cls.l, type="mod", slack_channel="#test_mods"
        )
        cls.lc = LeagueChannel.objects.create(
            league=cls.l, type="captains", slack_channel="#test_captains"
        )

    @patch("heltour.tournament.notify.channel_message", autospec=True)
    def test_send_notification(self, sm):
        tm = "test message"
        atm = "another test message"
        result = _send_notification(notification_type="mod", league=self.l, text=tm)
        self.assertEqual(result, None)
        sm.assert_called_once_with(channel="#test_mods", text=tm)
        sm.reset_mock()
        result_c = _send_notification(
            notification_type="captains", league=self.l, text=atm
        )
        self.assertEqual(result_c, None)
        sm.assert_called_once_with(channel="#test_captains", text=atm)

    @patch("heltour.tournament.notify.direct_user_message", autospec=True)
    def test_message_user(self, sm):
        tm = "hello, how are you"
        atm = "you want to play against @random_user?"
        result = _message_user(league=self.l, username="glbert", text=tm)
        self.assertEqual(result, None)
        sm.assert_called_once_with(username="glbert", text=tm, userid=0)
        sm.reset_mock()
        result = _message_user(league=self.l, username="blah_$_blah", text=atm)
        sm.assert_called_once_with(username="blah_$_blah", text=atm, userid=0)

    @patch("heltour.tournament.notify.multiple_user_message", autospec=True)
    def test_message_multiple_users(self, sm):
        tm = "you people should schedule your games! #scheduling"
        users = ["glbert", "test_user", "lakinwecker", "chesster"]
        result = _message_multiple_users(
            league=self.l,
            usernames= users,
            text=tm,
            userids=["1", "3", "7", "12"],
        )
        self.assertEqual(result, None)
        sm.assert_called_once_with(
            usernames=users, text=tm, userids=["1", "3", "7", "12"]
        )

    @patch("heltour.tournament.lichessapi.send_mail")
    def test_lichess_message(self, lichessapi_sm):
        tm = "your game is starting soon."
        result = _lichess_message(
            league=self.l, username="Lichess4545", subject="test", text=tm
        )
        self.assertEqual(result, None)
        lichessapi_sm.assert_called_once_with(
            "Lichess4545", "test", "your game is starting soon."
        )

    def test_offset_str(self):
        self.assertEqual(_offset_str(None), "?")
        self.assertEqual(_offset_str(timedelta(hours=1)), "1 hour")
        self.assertEqual(_offset_str(timedelta(hours=3)), "3 hours")
        self.assertEqual(_offset_str(timedelta(hours=3, minutes=5)), "185 minutes")


@patch(
    "heltour.tournament.notify.link",
    side_effect=lambda text, url: f"[{text}]({url})",
    autospec=True,
)
@patch(
    "heltour.tournament.notify.userlink_silent",
    side_effect=lambda user: f"@_{user.lichess_username}",
    autospec=True,
)
@patch("heltour.tournament.notify._send_notification", autospec=True)
class RegistrationsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.l = get_league("lone")
        cls.l.enable_notifications = True
        cls.l.save()
        cls.lc = LeagueChannel.objects.create(
            league=cls.l, type="mod", slack_channel="#test_mods"
        )
        cls.s = get_season("lone")
        cls.s.start_date = timezone.now() - timedelta(hours=5)
        cls.s.save()
        cls.player_str = "Player10"
        with DisconnectSignal(
            signal=post_save,
            receiver=registration_saved,
            sender=Registration,
            dispatch_uid="heltour.tournament.notify",
        ):
            cls.reg = create_reg(season=cls.s, name=cls.player_str)
        cls.url_review = abs_url(
            reverse("admin:review_registration", args=[cls.reg.pk])
        )
        cls.url_regs = abs_url(reverse("admin:tournament_registration_changelist"))
        cls.pending_url = (
            f"{cls.url_regs}?status__exact=pending&season__id__exact={cls.s.pk}"
        )
        cls.registered_url = f"{cls.url_review}?_changelist_filters=status__exact%3Dpending%26season__id__exact%3D{cls.s.pk}"
        cls.message_str = f"@_{cls.player_str.lower()} (0) has [registered]({cls.registered_url}) for {cls.l.name}. [1 pending]({cls.pending_url})"

    def test_registration_saved_preseason(self, sn, ul_s, link):
        self.s.start_date = timezone.now() + timedelta(hours=5)
        registration_saved(instance=self.reg, created=True)
        sn.assert_not_called()
        setting = self.s.league.get_leaguesetting()
        setting.notify_for_pre_season_registrations = True
        setting.save()
        registration_saved(instance=self.reg, created=True)
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.player_str.lower())),
                call(SlackUser(lichess_username=self.player_str.lower())),
            ]
        )
        link.assert_has_calls(
            [
                call(
                    text="registered",
                    url=self.registered_url,
                ),
                call(
                    text="1 pending",
                    url=self.pending_url,
                ),
                call(
                    text="registered",
                    url=self.registered_url,
                ),
                call(
                    text="1 pending",
                    url=self.pending_url,
                ),
            ]
        )
        sn.assert_called_once_with(
            "mod",
            self.l,
            self.message_str,
        )

    def test_registration_saved(self, sn, ul_s, link):
        registration_saved(instance=self.reg, created=True)
        ul_s.assert_has_calls([call(SlackUser(lichess_username=self.player_str.lower()))])
        link.assert_has_calls(
            [
                call(
                    text="registered",
                    url=self.registered_url,
                ),
                call(
                    text="1 pending",
                    url=self.pending_url,
                ),
            ]
        )
        sn.assert_called_once_with(
            "mod",
            self.l,
            self.message_str,
        )

    def test_notify_mods_pending_regs(self, sn, ul_s, link):
        r = get_round(league_type="lone", round_number=1)
        notify_mods_pending_regs(round_=r)
        url = abs_url(reverse("admin:tournament_registration_changelist"))

        link.assert_called_once_with(
            url=f"{url}?status__exact=pending&season__id__exact={r.season.pk}",
            text="1 pending registrations",
        )
        sn.assert_called_once_with(
            "mod", self.l, f"[1 pending registrations]({self.pending_url})"
        )


@patch("heltour.tournament.notify.link", return_value="link", autospec=True)
@patch(
    "heltour.tournament.notify.userlink_silent", return_value="@silent", autospec=True
)
@patch("heltour.tournament.notify._send_notification", autospec=True)
class ModNotifications(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.r = get_round(league_type="lone", round_number=1)
        cls.p = get_player("Player1")
        cls.p2 = get_player("Player2")
        cls.p3 = get_player("Player3")
        cls.p4 = get_player("Player4")
        cls.p_lower = cls.p.lichess_username.lower()
        cls.p3_lower = cls.p3.lichess_username.lower()
        cls.p4_lower = cls.p4.lichess_username.lower()
        cls.p4.slack_user_id = "4201"
        cls.p4.save()
        with (
            patch("heltour.tournament.notify.userlink_silent"),
            patch("heltour.tournament.notify.link"),
        ):
            cls.reg = PlayerLateRegistration.objects.create(round=cls.r, player=cls.p)
            cls.withdrawal = PlayerWithdrawal.objects.create(round=cls.r, player=cls.p)
            cls.pp = LonePlayerPairing.objects.create(
                white=cls.p, black=cls.p2, result="1F-0X", pairing_order=1, round=cls.r
            )
        cls.pp2 = LonePlayerPairing.objects.create(
            white=cls.p3, black=cls.p4, pairing_order=2, round=cls.r
        )

    def test_latereg_saved(self, sn, ul_s, link):
        latereg_saved(instance=self.reg, created=True)
        url = abs_url(reverse("admin:manage_players", args=[self.r.season.pk]))
        ul_s.assert_called_once_with(
            SlackUser(lichess_username=self.p.lichess_username.lower())
        )
        link.assert_called_once_with(text="added", url=url)
        sn.assert_called_once_with(
            "mod",
            self.reg.round.season.league,
            f"@silent link for round {self.r.number}",
        )

    def test_withdrawal(self, sn, ul_s, link):
        withdrawal_saved(instance=self.withdrawal, created=True)
        url = abs_url(reverse("admin:manage_players", args=[self.r.season.pk]))
        ul_s.assert_called_once_with(SlackUser(lichess_username=self.p.lichess_username.lower()))
        link.assert_called_once_with(text="withdrawn", url=url)
        sn.assert_called_once_with(
            "mod",
            self.withdrawal.round.season.league,
            f"@silent link for round {self.r.number}",
        )

    def test_pairing_forfeit_changed(self, sn, ul_s, link):
        pairing_forfeit_changed(instance=self.pp)
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p.lichess_username.lower())),
                call(SlackUser(lichess_username=self.p2.lichess_username.lower())),
            ]
        )
        sn.assert_called_with(
            "mod",
            self.pp.round.season.league,
            "@silent vs @silent 1F-0X",
        )

    def test_player_account_status_changed(self, sn, ul_s, link):
        player_account_status_changed(
            instance=self.p, old_value="normal", new_value="closed"
        )
        url = abs_url(
            reverse(
                "by_league:player_profile",
                args=[self.r.season.league.tag, self.p.lichess_username],
            )
        )
        link.assert_has_calls(
            [
                call(
                    url=f"https://lichess.org/@/{self.p.lichess_username}",
                    text="lichess",
                ),
                call(url=url, text="Player profile"),
            ],
        )
        ul_s.assert_called_once_with(
            SlackUser(lichess_username=self.p.lichess_username.lower())
        )
        sn.assert_called_once_with(
            "mod", self.r.season.league, "@silent marked as closed on link. link"
        )
        sn.reset_mock()
        ul_s.reset_mock()
        link.reset_mock()
        player_account_status_changed(
            instance=self.p, old_value="closed", new_value="normal"
        )
        ul_s.assert_called_once_with(SlackUser(lichess_username=self.p_lower))
        link.assert_has_calls(
            [
                call(
                    url=f"https://lichess.org/@/{self.p.lichess_username}",
                    text="lichess",
                ),
                call(url=url, text="Player profile"),
            ]
        )
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            "@silent link account status changed from closed to normal. link",
        )

    def test_notify_mods_unscheduled(self, sn, ul_s, link):
        notify_mods_unscheduled(round_=self.r)
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p3_lower)),
                call(SlackUser(id="4201", lichess_username=self.p4_lower)),
            ]
        )
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            f"{self.r} - The following games are unscheduled: @silent vs @silent",
        )

    def test_notify_mods_missing_result(self, sn, ul_s, link):
        notify_mods_no_result(round_=self.r)
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p3_lower)),
                call(SlackUser(id="4201", lichess_username=self.p4_lower)),
            ]
        )
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            f"{self.r} - The following games are missing results: @silent vs @silent",
        )

    def test_notify_mods_pairings_published(self, sn, ul_s, link):
        notify_mods_pairings_published(round_=self.r)
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            f"{self.r} pairings published.",
        )

    def test_notify_mods_round_start_done(self, sn, ul_s, link):
        notify_mods_round_start_done(round_=self.r)
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            f"{self.r} notifications sent.",
        )

    def test_pairings_generated(self, sn, ul_s, link):
        pairings_generated(round_=self.r)
        url = abs_url(reverse("admin:review_pairings", args=[self.r.pk]))
        link.assert_called_once_with(text="Review", url=url)
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            f"Pairings generated for round {self.r.number}. link",
        )

    def test_starting_round_transition(self, sn, ul_s, link):
        starting_round_transition(
            season=self.r.season, msg_list=[("blah", None), ("bosh", None)]
        )
        sn.assert_called_once_with(
            "mod",
            self.r.season.league,
            "Starting automatic round transition...\nblah\nbosh",
        )


@patch("heltour.tournament.notify._message_user", autospec=True)
@patch("heltour.tournament.notify._send_notification", autospec=True)
class OtherNotifications(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.r = get_round(league_type="team", round_number=1)
        cls.r.publish_pairings = True
        with Shush():
            cls.r.save()
        cls.l = cls.r.season.league
        cls.l.enable_notifications = True
        cls.l.save()
        cls.team1 = get_team("Team 1")
        team2 = get_team("Team 2")
        tp1 = cls.team1.teammember_set.get(board_number=1)
        tp4 = team2.teammember_set.get(board_number=2)
        tp1.is_captain = True
        tp1.save()
        tp4.is_captain = True
        tp4.save()
        cls.p1 = tp1.player
        cls.p1_lower = cls.p1.lichess_username.lower()
        cls.p2 = get_player("Player2")
        cls.p2_lower = cls.p2.lichess_username.lower()
        cls.p3 = team2.teammember_set.get(board_number=1).player
        cls.p3_lower = cls.p3.lichess_username.lower()
        cls.p4_lower = tp4.player.lichess_username.lower()
        tp = TeamPairing.objects.create(
            white_team=cls.team1, black_team=team2, round=cls.r, pairing_order=0
        )
        cls.tpp1 = TeamPlayerPairing.objects.create(
            team_pairing=tp,
            board_number=1,
            white=cls.p1,
            black=cls.p3,
            white_confirmed=False,
            black_confirmed=False,
        )
        cls.tpp2 = TeamPlayerPairing.objects.create(
            team_pairing=tp,
            board_number=2,
            white=team2.teammember_set.get(board_number=2).player,
            black=cls.team1.teammember_set.get(board_number=2).player,
            white_confirmed=False,
            black_confirmed=False,
        )
        cls.cap_ping = f"<@{cls.p1_lower}>, <@{cls.p4_lower}>: "
        pb = Player.objects.create(lichess_username="PlayerB")
        cls.pb_lower = pb.lichess_username.lower()
        spb = SeasonPlayer.objects.create(player=pb, season=cls.r.season)
        cls.alt = Alternate.objects.create(season_player=spb, board_number=1)
        cls.im_msg = (
            "You have been paired for Round {round} in {season}.\n"
            "{white_link} (*italic*, {white_tz}) vs {black_link} (*italic*, {black_tz})\n"
            "Send a direct message to your opponent, {opponent_link}, within {contact_period}."
            "\nWhen you have agreed on a time, post it in {scheduling_channel_link}."
        )
        cls.mp_msg = (
            "You have been paired for Round {round} in {season}.\n"
            "{white_link} (*italic*, {white_tz}) vs {black_link} (*italic*, {black_tz})\n"
            "Message your opponent here within {contact_period}.\n"
            "When you have agreed on a time, post it in {scheduling_channel_link}."
        )
        cls.li_subject = "Round {round} - {league}"
        cls.li_msg = (
            "You have been paired for Round {round} in {season}.\n"
            "@{white} (white pieces, {white_tz}) vs @{black} (black pieces, {black_tz})"
            "\nMessage your opponent on Slack within {contact_period}.\n"
            "{slack_url}\n"
            "When you have agreed on a time, post it in {scheduling_channel}."
        )

    @patch(
        "heltour.tournament.notify.userlink_silent",
        autospec=True,
        return_value="silent_ul",
    )
    @patch(
        "heltour.tournament.notify.userlink_ping",
        autospec=True,
        return_value="ping_ul",
    )
    @patch("heltour.tournament.notify.link", autospec=True, return_value="link")
    def test_alternate_search_started(self, link, ul_p, ul_s, sn, mu):
        alternate_search_started(
            season=self.r.season, team=self.team1, board_number=1, round_=self.r
        )
        url = abs_url(
            reverse(
                "by_league:by_season:edit_availability",
                args=[self.r.season.league.tag, self.r.season.tag],
            )
        )
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p3_lower)),
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p1_lower)),
            ]
        )
        ul_p.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p4_lower)),
            ]
        )
        link.assert_called_once_with(text="click here", url=url)
        mu.assert_has_calls(
            [
                call(
                    self.l,
                    self.p1_lower,
                    "silent_ul: I am searching for an "
                    f"alternate to replace you for round {self.r.number}, since "
                    "you have been marked as unavailable. To stop the search and"
                    f" set yourself available again, link.",
                    "",
                ),
                call(
                    self.l,
                    self.p3_lower,
                    "silent_ul: Your opponent, "
                    "silent_ul, has been marked as "
                    "unavailable. I am searching for an alternate for you to "
                    "play, please be patient.",
                    "",
                ),
            ],
            any_order=True,
        )
        sn.assert_called_once_with(
            "captains",
            self.l,
            "ping_ul, ping_ul: I have started searching for an alternate for "
            f'silent_ul on board 1 of "{self.team1.name}" in '
            f"round {self.r.number}.",
        )

    @patch(
        "heltour.tournament.notify.userlink_silent",
        autospec=True,
        return_value="silent_ul",
    )
    @patch(
        "heltour.tournament.notify.userlink_ping",
        autospec=True,
        return_value="ping_ul",
    )
    def test_alternate_search_reminder(self, ul_p, ul_s, sn, mu):
        alternate_search_reminder(
            season=self.r.season, team=self.team1, board_number=1, round_=self.r
        )
        mu.assert_not_called()
        ul_p.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p4_lower)),
            ]
        )
        ul_s.assert_called_once_with(SlackUser(lichess_username=self.p1_lower))
        sn.assert_called_once_with(
            "captains",
            self.l,
            "ping_ul, ping_ul: I am still searching for an alternate for silent_ul"
            f' on board 1 of "{self.team1.name}" in round {self.r.number}.',
        )

    @patch(
        "heltour.tournament.notify.userlink_ping",
        autospec=True,
        return_value="ping_ul",
    )
    def test_alternate_search_all_contacted(self, ul_p, sn, mu):
        alternate_search_all_contacted(
            season=self.r.season,
            team=self.team1,
            board_number=1,
            round_=self.r,
            number_contacted=5,
        )
        ul_p.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p4_lower)),
            ]
        )
        sn.assert_called_once_with(
            "captains",
            self.l,
            "ping_ul, ping_ul: I have messaged every eligible alternate for board 1 of "
            f'"{self.team1.name}". Still waiting for responses from 5.',
        )

    @patch(
        "heltour.tournament.notify.userlink_ping",
        autospec=True,
        return_value="ping_ul",
    )
    def test_alternate_search_failed(self, ul_p, sn, mu):
        alternate_search_failed(
            season=self.r.season,
            team=self.team1,
            board_number=1,
            round_=self.r,
        )
        ul_p.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p4_lower)),
            ]
        )
        sn.assert_called_once_with(
            "captains",
            self.l,
            "ping_ul, ping_ul: Sorry, I could not find an alternate for board 1 of"
            f' "{self.team1.name}" in round {self.r.number}.',
        )

    @patch(
        "heltour.tournament.notify.userlink_silent",
        autospec=True,
        return_value="silent_ul",
    )
    @patch("heltour.tournament.notify.italic", autospec=True, return_value="*italic*")
    @patch("heltour.tournament.notify.send_pairing_notification", autospec=True)
    def test_notify_alternate_and_opponent(self, spn, italic, ul_s, sn, mu):
        aa = AlternateAssignment.objects.create(
            player=self.p2,
            replaced_player=self.p1,
            board_number=1,
            round=self.r,
            team=self.team1,
        )
        _notify_alternate_and_opponent(self.l, aa)
        sn.assert_not_called()
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p2_lower)),
                call(SlackUser(lichess_username=self.p3_lower)),
                call(SlackUser(lichess_username=self.p3_lower)),
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p2_lower)),
            ]
        )
        wp = "white pieces"
        bp = "black pieces"
        italic.assert_has_calls([call(wp), call(bp), call(wp), call(bp)])
        mu.assert_has_calls(
            [
                call(
                    self.l,
                    self.p2_lower,
                    "silent_ul: You are playing on board 1 of "
                    f'"{self.team1.name}". The team captain is silent_ul.\nPlease '
                    "contact your opponent, silent_ul, as"
                    " soon as possible.",
                    "",
                ),
                call(
                    self.l,
                    self.p3_lower,
                    "silent_ul: Your opponent, silent_ul, "
                    "has been replaced by an alternate. Please contact your new "
                    "opponent, silent_ul, as soon as possible.",
                    "",
                ),
            ],
            any_order=True,
        )
        spn.assert_called_once_with(
            "round_started",
            aa.team.get_teampairing(aa.round).teamplayerpairing_set.get(
                board_number=aa.board_number
            ),
            "You have been paired for Round {round} in {season}.\n"
            "{white_link} (*italic*, {white_tz}) vs {black_link} (*italic*, {black_tz})\n"
            "Send a direct message to your opponent, {opponent_link}, as soon as possible.\n"
            "When you have agreed on a time, post it in {scheduling_channel_link}.",
            "You have been paired for Round {round} in {season}.\n"
            "{white_link} (*italic*, {white_tz}) vs {black_link} (*italic*, {black_tz})\n"
            "Message your opponent here as soon as possible.\n"
            "When you have agreed on a time, post it in {scheduling_channel_link}.",
            "Round {round} - {league}",
            "You have been paired for Round {round} in {season}.\n"
            "@{white} (white pieces, {white_tz}) vs @{black} (black pieces, {black_tz})\n"
            "Message your opponent on Slack as soon as possible.\n"
            "{slack_url}\n"
            "When you have agreed on a time, post it in {scheduling_channel}.",
        )

    @patch(
        "heltour.tournament.notify.userlink_silent",
        autospec=True,
        return_value="silent_ul",
    )
    @patch(
        "heltour.tournament.notify.userlink_ping",
        autospec=True,
        return_value="ping_ul",
    )
    @patch("heltour.tournament.notify._notify_alternate_and_opponent", autospec=True)
    def test_alternate_assigned(self, naao, ul_p, ul_s, sn, mu):
        aa = AlternateAssignment.objects.create(
            player=self.p2,
            replaced_player=self.p1,
            board_number=1,
            round=self.r,
            team=self.team1,
        )
        naao.return_value = self.p3
        alternate_assigned(season=self.r.season, alt_assignment=aa)
        naao.assert_called_once_with(self.l, aa)
        ul_p.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p1_lower)),
                call(SlackUser(lichess_username=self.p4_lower))
            ]
        )
        ul_s.assert_has_calls(
            [
                call(SlackUser(lichess_username=self.p3_lower)),
                call(SlackUser(lichess_username=self.p2_lower)),
                call(SlackUser(lichess_username=self.p1_lower)),
            ]
        )
        sn.assert_called_once_with(
            "captains",
            self.l,
            "ping_ul, ping_ul: I have assigned silent_ul to "
            f'play on board 1 of "{self.team1.name}" in place of silent_ul for'
            f" round {self.r.number}. Their opponent, silent_ul"
            ", has been notified.",
        )

    @patch("heltour.tournament.notify.dm_link", autospec=True, return_value="dmlink")
    @patch(
        "heltour.tournament.notify.userlink_silent",
        autospec=True,
        return_value="silent_ul",
    )
    @patch("heltour.tournament.notify.link", autospec=True, return_value="link")
    @patch("heltour.tournament.notify._lichess_message", autospec=True)
    def test_alternate_needed(self, lm, link, ul_s, dm_l, sn, mu):
        self.r.publish_pairings = False
        self.r.save()
        alternate_needed(
            alternate=self.alt,
            round_=self.r,
            response_time=timedelta(hours=1),
            accept_url="/accept",
            decline_url="/decline",
        )
        sn.assert_not_called()
        dm_l.assert_called_once_with(usernames=[], userids=[], add_bot=True)
        ul_s.assert_called_once_with(
            SlackUser(lichess_username=self.alt.season_player.player.lichess_username.lower())
        )
        link.assert_has_calls(
            [
                call(url=abs_url("/accept"), text="Yes, I want to play"),
                call(url=abs_url("/decline"), text="No, maybe next week"),
            ]
        )
        mu.assert_called_once_with(
            league=self.l,
            username=self.pb_lower,
            text=f"silent_ul: A team needs an alternate for round {self.r.number}. "
            "Would you like to play? Please click one of the following links within 1 hour.\n"
            "link\nlink",
            userid="",
        )
        lm.assert_called_once_with(
            league=self.l,
            username=self.pb_lower,
            subject=f"Round {self.r.number} - {self.l.name}",
            text=f"A team needs an alternate for round {self.r.number}. Please check Slack for more information.\n"
            "dmlink",
        )

    def test_alternate_spots_filled(self, sn, mu):
        self.alt.status = "unresponsive"
        alternate_spots_filled(alternate=self.alt, response_time=timedelta(hours=1))
        mu.assert_called_once_with(
            league=self.l,
            username=self.pb_lower,
            text="All available alternate spots have now been filled. "
            "You've been moved to the bottom of the list since you didn't respond "
            "within 1 hour.",
            userid="",
        )

    @patch(
        "heltour.tournament.notify.userlink_silent",
        autospec=True,
        side_effect=lambda user: f"@_{user.lichess_username}",
    )
    @patch("heltour.tournament.notify.dm_link", autospec=True, return_value="dmlink")
    @patch("heltour.tournament.notify._lichess_message", autospec=True)
    @patch("heltour.tournament.notify._message_multiple_users", autospec=True)
    def test_send_pairing_notification(self, mmu, lm, dml, sn, mu, ul_s):
        mp = "mp msg for {league}, {season}, {round}: {white_link} vs {black_link}"
        send_pairing_notification(
            type_="round_started",
            pairing=self.tpp1,
            im_msg="im msg for {league}, {season}, {round}: {white_link} vs {black_link}",
            mp_msg=mp,
            li_subject="{league}, {season}, {round}",
            li_msg="li_msg for {league}, {season}, {round}: @{white} vs @{black}",
        )
        ul_s.assert_has_calls([])
        dml.assert_has_calls(
            [
                call(usernames=[self.p3_lower], userids=[''], add_bot=True),
                call(usernames=[self.p1_lower], userids=[''], add_bot=True),
            ]
        )
        mmu.assert_called_once_with(
            league=self.l,
            usernames=[self.p1_lower, self.p3_lower],
            text="mp msg for Team League, Test Season, 1: @_player1 vs @_player3",
            userids=["", ""],
        )
        lm.assert_has_calls(
            [
                call(
                    self.l,
                    self.p1_lower,
                    "Team League, Test Season, 1",
                    "li_msg for Team League, Test Season, 1: @player1 vs @player3",
                ),
                call(
                    self.l,
                    self.p3_lower,
                    "Team League, Test Season, 1",
                    "li_msg for Team League, Test Season, 1: @player1 vs @player3",
                ),
            ],
            any_order=True,
        )

    @patch("heltour.tournament.notify.italic", autospec=True, return_value="*italic*")
    @patch("heltour.tournament.notify.send_pairing_notification", autospec=True)
    def test_notify_players_round_start(self, spn, ital, sn, mu):
        notify_players_round_start(self.r)
        wp = "white pieces"
        bp = "black pieces"
        ital.assert_has_calls([call(wp), call(bp), call(wp), call(bp)])
        spn.assert_has_calls(
            [
                call(
                    "round_started",
                    PlayerPairing.objects.get(pk=self.tpp1.pk),
                    self.im_msg,
                    self.mp_msg,
                    self.li_subject,
                    self.li_msg,
                ),
                call(
                    "round_started",
                    PlayerPairing.objects.get(pk=self.tpp2.pk),
                    self.im_msg,
                    self.mp_msg,
                    self.li_subject,
                    self.li_msg,
                ),
            ]
        )

    @patch("heltour.tournament.notify.italic", autospec=True, return_value="*italic*")
    @patch("heltour.tournament.notify.send_pairing_notification", autospec=True)
    def test_notify_players_late_pairing(self, spn, italic, sn, mu):
        notify_players_late_pairing(round_=self.r, pairing=self.tpp1)
        wp = "white pieces"
        bp = "black pieces"
        italic.assert_has_calls([call(wp), call(bp), call(wp), call(bp)])
        spn.assert_called_once_with(
            "round_started",
            self.tpp1,
            self.im_msg,
            self.mp_msg,
            self.li_subject,
            self.li_msg,
        )

    @patch("heltour.tournament.notify.link", autospec=True, return_value="link")
    @patch("heltour.tournament.notify.italic", autospec=True, return_value="*italic*")
    @patch("heltour.tournament.notify.send_pairing_notification", autospec=True)
    def test_notify_players_game_time(self, spn, italic, link, sn, mu):
        notify_players_game_time(pairing=self.tpp1)
        wp = "white pieces"
        bp = "black pieces"
        italic.assert_has_calls([call(wp), call(bp), call(wp), call(bp)])
        link.assert_called_once_with(
            url="https://lichess.org/?user={opponent}#friend", text="lichess challenge"
        )
        spn.assert_called_once_with(
            "game_time",
            self.tpp1,
            "Your game is about to start.\n"
            "{white_link} (*italic*) vs {black_link} (*italic*)\n"
            "Send a link "
            "for a rated {time_control} game as {color}.",
            "Your game is about to start.\n"
            "{white_link} (*italic*) vs {black_link} (*italic*)\n"
            "Send a lichess challenge for a rated {time_control} game.",
            "Round {round} - {league}",
            "Your game is about to start.\n"
            "@{white} (white pieces) vs @{black} (black pieces)\n"
            "Send a challenge for a rated {time_control} game as {color}.\n"
            "https://lichess.org/?user={opponent}#friend",
        )

    @patch("heltour.tournament.notify.send_pairing_notification", autospec=True)
    def test_notify_players_game_started(self, spn, sn, mu):
        notify_players_game_started(
            pairing=self.tpp1,
            do_clockstart=False,
            clockstart_in=0,
            gameid="noid",
        )
        spn.assert_called_once_with(
            "game_started",
            self.tpp1,
            (
                "We created your game.\n"
                "<https://lichess.org/game/noid|Please join it here>."
            ),
            (
                "We created your game.\n"
                "<https://lichess.org/game/noid|Please join it here>."
            ),
            "",
            "",
        )
        spn.reset_mock()
        notify_players_game_started(
            pairing=self.tpp1,
            do_clockstart=True,
            clockstart_in=1,
            gameid="noid",
        )
        spn.assert_called_once_with(
            "game_started",
            self.tpp1,
            (
                "We created your game.\n"
                "<https://lichess.org/game/noid|Please join it here>.\n"
                "Clocks will start in about 1 minutes, "
                "but you can start making moves at any time."
            ),
            (
                "We created your game.\n"
                "<https://lichess.org/game/noid|Please join it here>.\n"
                "Clocks will start in about 1 minutes, "
                "but you can start making moves at any time."
            ),
            "",
            "",
        )


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=FakeChatClient(),
    autospec=True,
)
class PairingNotificationsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.l = get_league("lone")
        cls.l.enable_notifications = True
        cls.l.save()
        cls.p1 = get_player("Player1")
        cls.p2 = get_player("Player2")
        cls.p3 = get_player("Player3")
        p4 = get_player("Player4")
        p5 = get_player("Player5")
        p6 = get_player("Player6")
        cls.r1 = get_round("lone", round_number=1)
        cls.r1.publish_pairings = True
        with Shush():
            cls.r1.save()
        cls.lp1 = LonePlayerPairing.objects.create(
            white=cls.p1,
            black=cls.p2,
            round=cls.r1,
            pairing_order=1,
            scheduled_time=timezone.now(),
        )
        LeagueSetting.objects.filter(league=cls.l).update(start_games=True)
        PlayerBye.objects.create(
            round=cls.r1, type="full-point-pairing-bye", player=cls.p3
        )
        PlayerBye.objects.create(round=cls.r1, type="full-point-bye", player=p4)
        PlayerBye.objects.create(round=cls.r1, type="half-point-bye", player=p5)
        PlayerBye.objects.create(round=cls.r1, type="zero-point-bye", player=p6)

    @patch("heltour.tournament.notify.send_pairing_notification")
    def test_notify_scheduled_game(self, pn, nf):
        notify_players_game_scheduled(pairing=self.lp1, round_=self.r1)
        self.assertTrue(pn.called)
        self.assertEqual(pn.call_args.kwargs["type_"], "game_scheduled")
        self.assertEqual(pn.call_args.kwargs["pairing"], self.lp1)

    @patch("heltour.tournament.notify._message_user", autospec=True)
    @patch("heltour.tournament.notify._lichess_message", autospec=True)
    def test_bye_notification(self, lim, mu, nf):
        type_ = "round_started"
        subj = "li-subject"
        limsg = "li-test"
        msg = "test"
        player = "player3"
        send_bye_notification(
            type_=type_,
            player=self.p3,
            round_=self.r1,
            im_msg=msg,
            li_subject=subj,
            li_msg=limsg,
        )
        lim.assert_called_once_with(
            league=self.l, username=player, subject=subj, text=limsg
        )
        mu.assert_called_once_with(league=self.l, username=player, text=msg, userid="")

    @patch("heltour.tournament.notify._message_multiple_users", autospec=True)
    @patch("heltour.tournament.notify._message_user", autospec=True)
    @patch("heltour.tournament.notify._lichess_message", autospec=True)
    def test_notify_players_round_start(self, lim, mu, mmu, nf):
        #pp = PlayerPairing.objects.get(pk=self.lp1.pk)
        notify_players_round_start(round_=self.r1)
        mmu.assert_called_once_with(
            league=self.l,
            usernames=[
                self.p1.lichess_username.lower(), self.p2.lichess_username.lower()
            ],
            text=ANY,
            userids=["", ""],
        )
        lim.assert_has_calls(
            [
                call(self.l, self.p1.lichess_username.lower(), ANY, ANY),
                call(self.l, self.p2.lichess_username.lower(), ANY, ANY),
                call(
                    league=self.l,
                    username=self.p3.lichess_username.lower(),
                    subject=ANY,
                    text=ANY,
                ),
            ]
        )
        # sbn importantly not called more than once for non-pairing byes.
        mu.assert_has_calls(
            [
                call(
                    league=self.l,
                    username=self.p3.lichess_username.lower(),
                    text=(
                        "You have been given a full-point bye for Round "
                        "Test Season - Round 1 in Test Season due to there being "
                        "an odd number of players.\nIf you have any questions, "
                        "please summon the league mods. They may be able to find a "
                        "pairing for you before the end of the round."
                    ),
                    userid="",
                )
             ]
        )


@patch(
    "heltour.tournament.chatbackend.notifier",
    return_value=FakeChatClient(),
    autospec=True,
)
class AvailabilityModNotificationTestCase(TestCase):
# note: we have to use the captureOnCommitCallbacks context manager for these tests,
# otherwise the transaction.on_commit in PlayerAvailability.save is never triggered,
# since TestCases are wrapped in a commit that is rolled back at the end.
    @classmethod
    def setUpTestData(cls):
        createCommonLeagueData()
        cls.p1 = get_player("Player1")
        cls.p2 = get_player("Player2")
        cls.lr1 = get_round("lone", round_number=1)
        cls.lw = get_league("lone")
        League.objects.all().update(enable_notifications=True)
        LeagueChannel.objects.create(
            league=cls.lw, type="mod", slack_channel="#test_mods"
        )

    @patch("heltour.tournament.notify._send_notification")
    def test_notify_availability_change_team(self, mn, *args):
        tr1 = get_round("team", round_number=1)
        t1 = get_team("Team 1")
        t2 = get_team("Team 2")

        tp = TeamPairing.objects.create(
            white_team=t1, black_team=t2, round=tr1, pairing_order=0
        )
        TeamPlayerPairing.objects.create(
            team_pairing=tp,
            board_number=1,
            white=self.p1,
            black=self.p2,
            white_confirmed=False,
            black_confirmed=False,
        )
        with self.captureOnCommitCallbacks(execute=True):
            PlayerAvailability.objects.create(
                player=self.p1, round=tr1, is_available=False
            )
        # notification not called because it is a team league
        mn.assert_not_called()

    @patch("heltour.tournament.notify._send_notification")
    def test_notify_availability_change_lw_no_pairings(self, mn, *args):
        with self.captureOnCommitCallbacks(execute=True):
            PlayerAvailability.objects.create(
                player=self.p1, round=self.lr1, is_available=False
            )
        # notification not called because there are not pairings
        mn.assert_not_called()

    @patch("heltour.tournament.notify._send_notification")
    def test_notify_availability_change_lw_pairings_published(self, mn, *args):
        LonePlayerPairing.objects.create(
            white=self.p1,
            black=self.p2,
            round=self.lr1,
            pairing_order=1,
            scheduled_time=timezone.now(),
        )
        self.lr1.publish_pairings = True
        with self.captureOnCommitCallbacks(execute=True):
            PlayerAvailability.objects.create(
                player=self.p1, round=self.lr1, is_available=False
            )
        # notification not called because pairings are published
        mn.assert_not_called()

    @patch("heltour.tournament.notify._send_notification", autospec=True)
    def test_notify_availability_creation_lw(self, mn, *args):
        LonePlayerPairing.objects.create(
            white=self.p1,
            black=self.p2,
            round=self.lr1,
            pairing_order=1,
            scheduled_time=timezone.now(),
        )
        with self.captureOnCommitCallbacks(execute=True):
            PlayerAvailability.objects.create(
                player=self.p1, round=self.lr1, is_available=True
            )
        # unpublished pairings exist,
        # but creating with is_available=True does not change anything
        mn.assert_not_called()

    @patch("heltour.tournament.notify._send_notification", autospec=True)
    def test_notify_availability_change_lw(self, mn, *args):
        url = abs_url(reverse("admin:review_pairings", args=[self.lr1.pk]))
        LonePlayerPairing.objects.create(
            white=self.p1,
            black=self.p2,
            round=self.lr1,
            pairing_order=1,
            scheduled_time=timezone.now(),
        )
        with self.captureOnCommitCallbacks(execute=True):
            pa = PlayerAvailability.objects.create(
                player=self.p1, round=self.lr1, is_available=False
            )
        # unpublished pairings exist, notify called on creation
        mn.assert_called_once_with(
            "mod",
            self.lw,
            (
                "Player @player1 changed to NOT available for Round 1, "
                f"unpublished pairings already exist. [Review]({url})"
            ),
        )
        mn.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            pa.is_available = True
            pa.save()
        # unpublished pairings exist, notify called on edit
        mn.assert_called_once_with(
            "mod",
            self.lw,
            (
                "Player @player1 changed to available for Round 1, "
                f"unpublished pairings already exist. [Review]({url})"
            ),
        )
