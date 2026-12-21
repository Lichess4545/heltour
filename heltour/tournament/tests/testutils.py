import json
import logging
import math
import re
import socket
import urllib.request
from collections import defaultdict
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import responses
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils.crypto import get_random_string
from prometheus_client import REGISTRY
from prometheus_client.openmetrics.parser import text_string_to_metric_families

from heltour.tournament.chat_client import ChatClient
from heltour.tournament.chat_notifier import Notifier
from heltour.tournament.metrics_collector import ScrapeCollector
from heltour.tournament.models import (
    League,
    LonePlayerPairing,
    LonePlayerScore,
    Player,
    Registration,
    Round,
    Season,
    SeasonPlayer,
    Team,
    TeamMember,
    TeamPairing,
    TeamPlayerPairing,
    TeamScore,
)


def set_rating(player, rating, rating_type='classical'):
    player.profile = {'perfs': {rating_type: {'rating': rating}}}


def create_reg(season, name):
    pl, _ = Player.objects.get_or_create(lichess_username=name)
    return Registration.objects.create(
        season=season,
        status="pending",
        player=pl,
        email="a@test.com",
        has_played_20_games=True,
        can_commit=True,
        agreed_to_rules=True,
        agreed_to_tos=True,
        alternate_preference="full_time",
    )


def league_tag(league_type):
    return '%sleague' % league_type


def season_tag(league_type):
    return '%sseason' % league_type


def league_url(league_type, page_name):
    return reverse('by_league:%s' % page_name, args=[league_tag(league_type)])


def season_url(league_type, page_name):
    return reverse('by_league:by_season:%s' % page_name,
                   args=[league_tag(league_type), season_tag(league_type)])


def get_league(league_type):
    return League.objects.get(tag='%sleague' % league_type)


def get_season(league_type):
    return Season.objects.get(tag='%sseason' % league_type)


def get_player(player_name):
    return Player.objects.get(lichess_username__iexact=player_name)


def get_round(league_type: str, round_number: int) -> Round:
    return Round.objects.get(season=get_season(league_type), number=round_number)

def get_team(team_name: str) -> Team:
    return Team.objects.get(name=team_name)


def createCommonLeagueData(
    round_count: int = 3, team_count: int = 4, create_player_profiles: bool = False
) -> None:
    board_count = 2

    league = League.objects.create(name='Team League', tag=league_tag('team'),
                                   competitor_type='team',
                                   rating_type='classical')
    season = Season.objects.create(league=league, name='Test Season', tag=season_tag('team'),
                                   rounds=round_count, boards=board_count)
    league2 = League.objects.create(name='Lone League', tag=league_tag('lone'),
                                    competitor_type='lone',
                                    rating_type='classical')
    season2 = Season.objects.create(league=league2, name='Test Season', tag=season_tag('lone'),
                                    rounds=round_count)

    player_num = 1
    for n in range(1, team_count + 1):
        team = Team.objects.create(season=season, number=n, name=f"Team {n}")
        TeamScore.objects.create(team=team)
        for b in range(1, board_count + 1):
            player = Player.objects.create(
                lichess_username=f"Player{player_num}",
                profile={
                    "id": f"Player{player_num}",
                    "perfs": {"classical": {"games": 25, "rating": player_num*100}},
                } if create_player_profiles else None,
            )
            sp = SeasonPlayer.objects.create(season=season2, player=player)
            LonePlayerScore.objects.create(season_player=sp)
            player_num += 1
            TeamMember.objects.create(team=team, player=player, board_number=b)


class Shush:
    def __enter__(self):
        logging.disable(logging.CRITICAL)
        return self

    def __exit__(self, type, value, traceback):
        logging.disable(logging.NOTSET)
        if type is not None:
            logging.getLogger(__name__).error(f"Error {type}: {value}")
        return True


class ShushedLogs:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(Shush())


class FakeChatClient(ChatClient):
    def __init__(self):
        self.sent = []

    def chatbackend_render(self): return True
    def chatbackend(self): return "FakeChatBackend"
    def chatbackend_url(self): return "https://chat.example.com"
    def dm_link(self, usernames, userids, add_bot): return "link_to_dm"
    def userlink_silent(self, user): return f"@{user.lichess_username}"
    def italic(self, text): return f"*{text}*"
    def link(self, text, url): return f"[{text}]({url})"
    def channel_message(
        self, channel, text, topic="(no topic)"): self.sent.append((channel, text)
    )


class FakeChat:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.chat = FakeChatClient()
        cls.enterClassContext(
            patch(
                "heltour.tournament.chatbackend.notifier",
                return_value=Notifier(cls.chat),
            )
        )


class DisconnectSignal:
    def __init__(self, signal, receiver, sender, dispatch_uid=None):
        self.signal = signal
        self.receiver = receiver
        self.sender = sender
        self.dispatch_uid = dispatch_uid

    def __enter__(self):
        self.signal.disconnect(
            receiver=self.receiver,
            sender=self.sender,
            dispatch_uid=self.dispatch_uid,
        )

    def __exit__(self, type, value, traceback):
        self.signal.connect(
            receiver=self.receiver,
            sender=self.sender,
            dispatch_uid=self.dispatch_uid,
        )


def set_season_state(league_type, is_active=False, registration_open=False, is_completed=False):
    Season.objects.filter(tag=season_tag(league_type)).update(
        is_active=is_active, registration_open=registration_open, is_completed=is_completed)


def start_round(league_type, round_number=1):
    set_season_state(league_type, is_active=True)
    rounds = Round.objects.filter(season__tag=season_tag(league_type), number=round_number)
    rounds.update(publish_pairings=True)
    return rounds.get()


def create_lone_pairing(round_, white, black, **fields):
    order = LonePlayerPairing.objects.filter(round=round_).count() + 1
    return LonePlayerPairing.objects.create(round=round_, white=get_player(white),
                                            black=get_player(black), pairing_order=order, **fields)


def create_team_pairing(round_, *boards):
    white, black = get_team("Team 1"), get_team("Team 2")
    pairing = TeamPairing.objects.create(white_team=white, black_team=black, round=round_,
                                         pairing_order=1)
    for board, fields in enumerate(boards, start=1):
        TeamPlayerPairing.objects.create(
            team_pairing=pairing, board_number=board, **fields,
            white=white.teammember_set.get(board_number=board).player,
            black=black.teammember_set.get(board_number=board).player)
    return pairing


def metric_value(name, labels=None):
    wanted = (labels or {}).items()
    return sum(sample.value for family in REGISTRY.collect() for sample in family.samples
               if sample.name == name and wanted <= sample.labels.items())


class MetricAssertions:
    @contextmanager
    def assertMetricChanges(self, *changes):
        before = [metric_value(name, labels) for name, labels, _ in changes]
        yield
        problems = []
        for (name, labels, expected), start in zip(changes, before, strict=True):
            actual = metric_value(name, labels) - start
            if not math.isclose(actual, expected, abs_tol=1e-9):
                shown = ", ".join(f'{key}="{value}"' for key, value in labels.items())
                problems.append(f"{name}{{{shown}}} changed by {actual:g}, expected {expected:g}")
        if problems:
            self.fail("\n".join(problems))


def samples_by_name(families):
    samples = {}
    for family in families:
        samples.setdefault(family.name, {})
        for sample in family.samples:
            labels = tuple(value for _, value in sorted(sample.labels.items()))
            samples.setdefault(sample.name, {})[labels] = sample.value
    return samples


def scrape_collector():
    with patch("heltour.tournament.metrics_collector.connection"):
        return samples_by_name(ScrapeCollector().collect())


def scrape_metrics_port(port):
    request = urllib.request.Request(f"http://127.0.0.1:{port}/metrics", headers={
        "Accept": "application/openmetrics-text; version=1.0.0"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return samples_by_name(text_string_to_metric_families(response.read().decode()))


def free_port():
    with socket.socket() as sock:
        sock.bind(("", 0))
        return sock.getsockname()[1]


def begin_lichess_login(client, league_type="team"):
    response = client.get(league_url(league_type, "login"))
    return parse_qs(urlsplit(response.url).query)["state"][0]


class FakeLichess:
    def __enter__(self):
        self.http = responses.RequestsMock(assert_all_requests_are_fired=False).__enter__()
        self.worker_status = 200
        self.worker_results = defaultdict(list)
        worker_api = re.compile(re.escape(f"{settings.API_WORKER_HOST}/lichessapi/"))
        for method in (responses.GET, responses.POST):
            self.http.add_callback(method, worker_api, callback=self._worker_call)
        self.http.add(responses.POST, f"{settings.API_WORKER_HOST}/watch/add/", json={"ok": True})
        return self

    def __exit__(self, *exc_info):
        return self.http.__exit__(*exc_info)

    def worker_replies(self, path, *results):
        self.worker_results[path].extend(results)

    def accepts_login(self, username):
        token = {"access_token": f"token-{username}", "token_type": "bearer"}
        self.http.add(responses.POST, settings.LICHESS_OAUTH_TOKEN_URL, json=token)
        self.http.add(responses.GET, settings.LICHESS_OAUTH_ACCOUNT_URL, json={"username": username})
        self.http.add(responses.GET, settings.LICHESS_OAUTH_EMAIL_URL,
                      json={"email": f"{username}@example.com"})
        profile = {"perfs": {"classical": {"rating": 1500, "games": 30}}}
        self.worker_replies(f"api/user/{username}", json.dumps(profile))

    def rejects_login(self, status):
        self.http.add(responses.POST, settings.LICHESS_OAUTH_TOKEN_URL, status=status)

    def _worker_call(self, request):
        if self.worker_status != 200:
            return self.worker_status, {}, ""
        key = get_random_string(16)
        result = self.worker_results[urlsplit(request.url).path.removeprefix("/lichessapi/")].pop(0)
        if result is not None:
            cache.set(key, result, timeout=60)
        return 200, {}, key
