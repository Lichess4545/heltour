import logging
from unittest.mock import patch

from django.urls import reverse

from heltour.tournament.chat_client import ChatClient
from heltour.tournament.chat_notifier import Notifier
from heltour.tournament.models import (
    League,
    LonePlayerScore,
    Player,
    Registration,
    Round,
    Season,
    SeasonPlayer,
    Team,
    TeamMember,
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


class FakeChatClient(ChatClient):
    def chatbackend_render(self): return True
    def chatbackend(self): return "FakeChatBackend"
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
