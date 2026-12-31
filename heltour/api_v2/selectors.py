from dataclasses import dataclass
from datetime import datetime
from typing import Literal, TypeVar

from django.db.models import (
    BooleanField,
    CharField,
    ExpressionWrapper,
    F,
    Func,
    Model,
    Q,
    QuerySet,
    Value,
)

from heltour.tournament.api import ACTIVE_ROUND
from heltour.tournament.models import (
    League,
    LonePlayerPairing,
    Player,
    PlayerPairing,
    Round,
    Season,
    Team,
    TeamPlayerPairing,
    game_link_regex,
    result_is_forfeit,
)

Row = TypeVar("Row", bound=Model)

GAME_LINK: str = game_link_regex.pattern
GAME_ID_OF_GAME_LINK = r"\3"


@dataclass(frozen=True)
class LeagueWithRounds:
    league: League
    rounds: QuerySet[Round]


@dataclass(frozen=True)
class RoundWithPairings:
    round: Round
    team_boards: QuerySet[TeamPlayerPairing]
    lone_pairings: QuerySet[LonePlayerPairing]


@dataclass(frozen=True)
class GameSide:
    player: Player | None
    rating: int | None
    team: Team | None
    points: float | None


@dataclass(frozen=True)
class PlayedGame:
    id: str
    round: Round
    board: int | None
    scheduled_at: datetime | None
    forfeit: Literal[True] | None
    white: GameSide
    black: GameSide


@dataclass(frozen=True)
class GamesPage:
    games: list[PlayedGame]
    next_position: int | None


def leagues(active: bool | None) -> QuerySet[League]:
    ordered = League.objects.order_by("display_order", "tag")
    return ordered if active is None else ordered.filter(is_active=active)


def league(tag: str) -> League | None:
    return League.objects.filter(tag=tag).first()


def league_with_rounds(tag: str) -> LeagueWithRounds | None:
    found = league(tag)
    if found is None:
        return None
    return LeagueWithRounds(found, rounds_of(found))


def rounds_of(league: League, active: bool | None = None) -> QuerySet[Round]:
    rounds = all_rounds().filter(season__league=league)
    return rounds if active is None else rounds.filter(active=active)


def round_with_pairings(tag: str, round_id: int) -> RoundWithPairings | None:
    round_ = all_rounds().filter(season__league__tag=tag, pk=round_id).first()
    if round_ is None:
        return None
    return RoundWithPairings(round_, team_boards_of(round_), lone_pairings_of(round_))


def seasons(league_tag: str | None = None) -> QuerySet[Season]:
    active_newest_first = uncached(
        Season.objects.filter(is_active=True)
        .select_related("league")
        .order_by("-start_date", "-id")
    )
    if league_tag is None:
        return active_newest_first
    return active_newest_first.filter(league__tag=league_tag)


def season(league_tag: str, season_tag: str) -> Season | None:
    return seasons(league_tag).filter(tag=season_tag).first()


def seasons_exist(league_tag: str | None, season_tag: str | None) -> bool:
    if season_tag is not None:
        return seasons(league_tag).filter(tag=season_tag).exists()
    if league_tag is not None:
        return uncached(League.objects.filter(tag=league_tag)).exists()
    return True


def games_page(
    league_tag: str | None, season_tag: str | None, position: int, size: int
) -> GamesPage:
    rows: list[TeamPlayerPairing | LonePlayerPairing] = [
        *team_games(league_tag, season_tag).filter(pk__gt=position)[: size + 1],
        *lone_games(league_tag, season_tag).filter(pk__gt=position)[: size + 1],
    ]
    rows.sort(key=lambda pairing: pairing.pk)
    page = rows[:size]
    return GamesPage(
        [played_game(pairing) for pairing in page],
        page[-1].pk if len(rows) > size else None,
    )


def game(league_tag: str, season_tag: str, game_id: str) -> PlayedGame | None:
    first_two: list[TeamPlayerPairing | LonePlayerPairing] = [
        *with_game_id(team_games(league_tag, season_tag), game_id)[:2],
        *with_game_id(lone_games(league_tag, season_tag), game_id)[:2],
    ]
    if len(first_two) > 1:
        raise PlayerPairing.MultipleObjectsReturned
    return played_game(first_two[0]) if first_two else None


def played_game(pairing: TeamPlayerPairing | LonePlayerPairing) -> PlayedGame:
    if isinstance(pairing, TeamPlayerPairing):
        return game_of(
            pairing,
            pairing.team_pairing.round,
            pairing.board_number,
            pairing.white_team(),
            pairing.black_team(),
        )
    return game_of(pairing, pairing.round)


def game_of(
    pairing: PlayerPairing,
    round_: Round,
    board: int | None = None,
    white_team: Team | None = None,
    black_team: Team | None = None,
) -> PlayedGame:
    return PlayedGame(
        id=pairing.game_id(),
        round=round_,
        board=board,
        scheduled_at=pairing.scheduled_time,
        forfeit=True if result_is_forfeit(pairing.result) else None,
        white=GameSide(
            pairing.white, pairing.white_rating, white_team, pairing.white_score()
        ),
        black=GameSide(
            pairing.black, pairing.black_rating, black_team, pairing.black_score()
        ),
    )


def team_games(
    league_tag: str | None, season_tag: str | None
) -> QuerySet[TeamPlayerPairing]:
    boards = TeamPlayerPairing.objects.select_related(
        "white",
        "black",
        "team_pairing__round__season__league",
        "team_pairing__white_team",
        "team_pairing__black_team",
    )
    return games_of(boards, "team_pairing__round", league_tag, season_tag)


def lone_games(
    league_tag: str | None, season_tag: str | None
) -> QuerySet[LonePlayerPairing]:
    pairings = LonePlayerPairing.objects.select_related(
        "white", "black", "round__season__league"
    )
    return games_of(pairings, "round", league_tag, season_tag)


def games_of(
    pairings: QuerySet[Row],
    round_: str,
    league_tag: str | None,
    season_tag: str | None,
) -> QuerySet[Row]:
    games = uncached(
        pairings.filter(
            game_link__regex=GAME_LINK,
            **{
                f"{round_}__publish_pairings": True,
                f"{round_}__season__is_active": True,
            },
        )
        .defer("white__profile", "black__profile")
        .order_by("pk")
    )
    if league_tag is not None:
        games = games.filter(**{f"{round_}__season__league__tag": league_tag})
    if season_tag is not None:
        games = games.filter(**{f"{round_}__season__tag": season_tag})
    return games


def with_game_id(games: QuerySet[Row], game_id: str) -> QuerySet[Row]:
    return games.alias(
        game_id_of_game_link=Func(
            F("game_link"),
            Value(GAME_LINK),
            Value(GAME_ID_OF_GAME_LINK),
            function="regexp_replace",
            output_field=CharField(),
        )
    ).filter(game_id_of_game_link=game_id)


def all_rounds() -> QuerySet[Round]:
    return uncached(
        Round.objects.filter(publish_pairings=True)
        .select_related("season")
        .annotate(active=ExpressionWrapper(ACTIVE_ROUND, output_field=BooleanField()))
        .order_by("-season__start_date", "-season__id", "-number")
    )


def team_boards_of(round_: Round) -> QuerySet[TeamPlayerPairing]:
    return uncached(
        TeamPlayerPairing.objects.filter(team_pairing__round=round_)
        .select_related(
            "white",
            "black",
            "team_pairing__round__season__league",
            "team_pairing__white_team",
            "team_pairing__black_team",
        )
        .order_by("team_pairing__pairing_order", "board_number")
    )


def lone_pairings_of(round_: Round) -> QuerySet[LonePlayerPairing]:
    return uncached(
        LonePlayerPairing.objects.filter(round=round_)
        .select_related("white", "black", "round__season__league")
        .order_by("pairing_order")
    )


def player_with_email(normalized_email: str) -> Player | None:
    players = uncached(
        Player.objects.filter(
            Q(normalized_email=normalized_email)
            | Q(oauth_token__normalized_account_email=normalized_email)
        )
    )
    first_two = list(players[:2])
    if len(first_two) > 1:
        raise Player.MultipleObjectsReturned
    return first_two[0] if first_two else None


def player(lichess_username: str) -> Player | None:
    return uncached(
        Player.objects.filter(lichess_username__iexact=lichess_username)
    ).first()


def players_linked_to(chat_user_id: str) -> QuerySet[Player]:
    return uncached(
        Player.objects.filter(slack_user_id=chat_user_id).order_by("lichess_username")
    )


def uncached(rows: QuerySet[Row]) -> QuerySet[Row]:
    uncached_rows: QuerySet[Row] = rows.nocache()  # type: ignore[attr-defined]  # ty: ignore[missing-attribute]
    return uncached_rows
