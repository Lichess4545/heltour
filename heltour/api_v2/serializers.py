import re
from base64 import b64decode, urlsafe_b64encode
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from django.conf import settings
from django.db.models import QuerySet
from django.utils.crypto import constant_time_compare, salted_hmac
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field, inline_serializer
from rest_framework import serializers
from rest_framework.fields import empty
from rest_framework.utils.serializer_helpers import ReturnDict

from heltour.api_v2.selectors import (
    GameSide,
    GamesPage,
    LeagueWithRounds,
    PlayedGame,
    RoundWithPairings,
)
from heltour.tournament import email_addresses
from heltour.tournament.api import UpdatedPairing, export_time_control
from heltour.tournament.models import (
    RESULT_OPTIONS,
    League,
    LonePlayerPairing,
    Player,
    PlayerPairing,
    Round,
    Season,
    Team,
    TeamPairing,
    TeamPlayerPairing,
    get_gamelink_from_gameid,
    normalize_gamelink,
    result_is_forfeit,
)

ZULIP_USER_ID = re.compile(r"[1-9][0-9]*")

Instance = TypeVar("Instance")
Pairing = TypeVar("Pairing", bound=PlayerPairing)

PAGE_TOKEN_SALT = "heltour.api_v2.page_token"
DEFAULT_PAGE_SIZE = 500
MAX_PAGE_SIZE = 1000


class WithoutNullsSerializer(serializers.Serializer[Instance]):
    omitted_when_null: tuple[str, ...] = ()
    never_present: tuple[str, ...] = ()

    def to_representation(self, instance: Instance) -> dict[str, Any]:
        represented = super().to_representation(instance)
        return {key: value for key, value in represented.items() if value is not None}


@extend_schema_field(OpenApiTypes.INT64)
class EpochMillisecondsField(serializers.Field[datetime, Any, int, Any]):
    def to_representation(self, value: datetime) -> int:
        return round(value.timestamp() * 1000)

    def to_internal_value(self, data: Any) -> datetime:
        if type(data) is int:
            with suppress(ValueError, OverflowError, OSError):
                return datetime.fromtimestamp(data / 1000, UTC)
        raise serializers.ValidationError(
            "Enter a timestamp in milliseconds since the Unix epoch."
        )


class ExplicitBooleanField(serializers.BooleanField):
    """A boolean that a form can leave out without it counting as `false`."""

    default_empty_html = empty


class ActiveQuerySerializer(serializers.Serializer[None]):
    active = serializers.BooleanField(
        allow_null=True,
        default=None,
        help_text="`true` lists only active ones, and `false` only inactive ones.",
    )


class PageQuerySerializer(serializers.Serializer[None]):
    pageSize = serializers.IntegerField(default=0, min_value=0)
    pageToken = serializers.CharField(
        default="",
        allow_blank=True,
        help_text="The `nextPageToken` of the previous page.",
    )

    def validate_pageSize(self, size: int) -> int:
        return min(size or DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE)

    def validate_pageToken(self, token: str) -> int:
        try:
            return position_of(token, self.context["request"].path) if token else 0
        except ValueError as malformed:
            raise serializers.ValidationError(
                "Enter a valid page token."
            ) from malformed


def page_token(position: int, list_path: str) -> str:
    masked = (position ^ mask_of(list_path)).to_bytes(8, "big")
    sealed = masked + seal_of(masked, list_path)
    return urlsafe_b64encode(sealed).decode().rstrip("=")


def position_of(page_token: str, list_path: str) -> int:
    padded = page_token + "=" * (-len(page_token) % 4)
    sealed = b64decode(padded, altchars=b"-_", validate=True)
    masked, seal = sealed[:8], sealed[8:]
    if not constant_time_compare(seal, seal_of(masked, list_path)):
        raise ValueError
    return int.from_bytes(masked, "big") ^ mask_of(list_path)


def mask_of(list_path: str) -> int:
    return int.from_bytes(digest(list_path)[:8], "big")


def seal_of(masked: bytes, list_path: str) -> bytes:
    return digest(f"{masked.hex()}{list_path}")[:8]


def digest(value: str) -> bytes:
    return salted_hmac(PAGE_TOKEN_SALT, value, algorithm="sha256").digest()


class EmailSerializer(serializers.Serializer[None]):
    email = serializers.CharField()

    def validate_email(self, email: str) -> str:
        normalized = email_addresses.normalized(email)
        if not normalized:
            raise serializers.ValidationError("Enter a valid email address.")
        return normalized


class ChatUserIdSerializer(serializers.Serializer[None]):
    chatUserId = serializers.CharField(max_length=255)

    def validate_chatUserId(self, chat_user_id: str) -> str:
        if settings.USE_CHATBACKEND == "zulip" and not ZULIP_USER_ID.fullmatch(
            chat_user_id
        ):
            raise serializers.ValidationError("Enter a Zulip user id.")
        return chat_user_id


class PlayerContactSerializer(serializers.Serializer[None]):
    sender = serializers.CharField(
        help_text="The lichess username of the player who sent the message."
    )
    recipient = serializers.CharField(
        help_text="The lichess username of the player who received the message."
    )


class UpdatedPairingsSerializer(serializers.Serializer[dict[str, int]]):
    updated = serializers.IntegerField(help_text="The number of updated pairings.")


class UnfinishedRoundSerializer(serializers.Serializer[None]):
    season = serializers.CharField(
        required=False,
        help_text=(
            "The tag of an active season. Without it, the request uses the newest "
            "active season that has an unfinished round."
        ),
    )
    round = serializers.IntegerField(
        required=False,
        help_text=(
            "The `number` of a round, not its `id`. Without it, the request uses "
            "the first unfinished round."
        ),
    )


class PlayerAvailabilitySerializer(UnfinishedRoundSerializer):
    player = serializers.CharField(help_text="The lichess username of the player.")
    available = ExplicitBooleanField()


class AlternateAssignmentSerializer(UnfinishedRoundSerializer):
    team = serializers.IntegerField(help_text="The `number` of the team.")
    board = serializers.IntegerField(min_value=1, help_text="The number of the board.")
    player = serializers.CharField(
        help_text="The lichess username of the player who takes the board."
    )


class PairingUpdateSerializer(serializers.Serializer[None]):
    season = serializers.CharField(
        required=False,
        help_text="The tag of a season. Without it, every active season counts.",
    )
    white = serializers.CharField(
        help_text="The lichess username or the chat user id of a player."
    )
    black = serializers.CharField(
        help_text="The lichess username or the chat user id of the opponent."
    )
    strict = serializers.BooleanField(
        default=False,
        help_text=(
            "`true` refuses swapped colors, and another game link or result than the "
            "one the pairing has."
        ),
    )
    gameLink = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="The link of the lichess game. An empty text removes the link.",
    )
    result = serializers.ChoiceField(
        [value for value, _ in RESULT_OPTIONS],
        required=False,
        allow_blank=True,
        help_text=(
            "The score of white, then of black. `X` and `F` mark a forfeit, and `Z` "
            "marks a scheduling draw. An empty text removes the result."
        ),
    )
    scheduledAt = EpochMillisecondsField(
        required=False,
        help_text=(
            "A new time removes the confirmations of both players, also those in "
            "the same request."
        ),
    )
    whiteConfirmed = ExplicitBooleanField(
        required=False, help_text="Whether white confirmed the scheduled time."
    )
    blackConfirmed = ExplicitBooleanField(
        required=False, help_text="Whether black confirmed the scheduled time."
    )

    def validate_gameLink(self, game_link: str) -> str:
        normalized, valid = normalize_gamelink(game_link)
        if not valid:
            raise serializers.ValidationError("Enter the link of a lichess game.")
        link: str = normalized
        return link


class LeagueSerializer(WithoutNullsSerializer[League]):
    omitted_when_null = ("timeControl",)

    tag = serializers.CharField()
    name = serializers.CharField()
    competitorType = serializers.SerializerMethodField(method_name="competitor_type")
    timeControl = serializers.SerializerMethodField(method_name="time_control")
    variant = serializers.CharField()
    rated = serializers.BooleanField(source="games_are_rated")
    active = serializers.BooleanField(source="is_active")

    def competitor_type(self, league: League) -> Literal["team", "lone"]:
        return "team" if league.is_team_league() else "lone"

    @extend_schema_field(
        inline_serializer(
            "TimeControl",
            {
                "initial": serializers.IntegerField(),
                "increment": serializers.IntegerField(),
            },
        )
    )
    def time_control(self, league: League) -> dict[str, int] | None:
        return export_time_control(league)


class LeaguesSerializer(serializers.Serializer[QuerySet[League]]):
    leagues = LeagueSerializer(many=True, source="*")


class SeasonSerializer(WithoutNullsSerializer[Season]):
    omitted_when_null = ("boards", "startsAt")

    name = serializers.SerializerMethodField()
    tag = serializers.CharField()
    title = serializers.CharField(source="name")
    league = serializers.CharField(source="league.tag")
    rounds = serializers.IntegerField()
    boards = serializers.IntegerField()
    startsAt = EpochMillisecondsField(source="start_date")
    completed = serializers.BooleanField(source="is_completed")

    def get_name(self, season: Season) -> str:
        return season_name(season)


class SeasonsSerializer(serializers.Serializer[QuerySet[Season]]):
    seasons = SeasonSerializer(many=True, source="*")


def season_name(season: Season) -> str:
    return f"leagues/{season.league.tag}/seasons/{season.tag}"


class RoundSerializer(WithoutNullsSerializer[Round]):
    omitted_when_null = ("startsAt", "endsAt")

    id = serializers.IntegerField()
    season = serializers.CharField(source="season.tag")
    number = serializers.IntegerField()
    startsAt = EpochMillisecondsField(source="start_date")
    endsAt = EpochMillisecondsField(source="end_date")
    pairingsPublished = serializers.BooleanField(source="publish_pairings")
    completed = serializers.BooleanField(source="is_completed")
    active = serializers.BooleanField()


class RoundsSerializer(serializers.Serializer[QuerySet[Round]]):
    rounds = RoundSerializer(many=True, source="*")


class LeagueWithRoundsSerializer(serializers.Serializer[LeagueWithRounds]):
    def to_representation(self, instance: LeagueWithRounds) -> dict[str, Any]:
        return {
            **LeagueSerializer(instance.league).data,
            **RoundsSerializer(instance.rounds).data,
        }


@dataclass(frozen=True)
class Side:
    player: Player | None
    rating: int | None
    team: int | None
    points: float | None


@dataclass(frozen=True)
class TeamPoints:
    team: Team
    points: float


class UserSerializer(WithoutNullsSerializer[Player]):
    name = serializers.CharField(source="lichess_username")
    id = serializers.SerializerMethodField(method_name="user_id")

    def user_id(self, player: Player) -> str:
        return player.lichess_username.lower()


class UpdatedPairingSerializer(serializers.Serializer[UpdatedPairing]):
    id = serializers.IntegerField(source="pairing.id")
    white = UserSerializer(source="pairing.white")
    black = UserSerializer(source="pairing.black")
    reversed = serializers.BooleanField(
        help_text="Whether the pairing has the colors the other way around."
    )
    gameLinkChanged = serializers.BooleanField(source="game_link_changed")
    resultChanged = serializers.BooleanField(source="result_changed")


class PlayersSerializer(serializers.Serializer[QuerySet[Player]]):
    players = UserSerializer(many=True, source="*")


class ChatAccountSerializer(UserSerializer):
    omitted_when_null = ("chatUserId",)

    chatUserId = serializers.SerializerMethodField(method_name="chat_user_id")

    def chat_user_id(self, player: Player) -> str | None:
        return player.slack_user_id or None


class SideSerializer(WithoutNullsSerializer[Side]):
    omitted_when_null = ("user", "rating", "team", "points")

    user = UserSerializer(source="player")
    rating = serializers.IntegerField()
    team = serializers.IntegerField()
    points = serializers.FloatField()


class GameSerializer(WithoutNullsSerializer[str]):
    id = serializers.CharField(source="*")
    url = serializers.SerializerMethodField()

    def get_url(self, game_id: str) -> str:
        url: str = get_gamelink_from_gameid(game_id)
        return url


class TeamPointsSerializer(WithoutNullsSerializer[TeamPoints]):
    number = serializers.IntegerField(source="team.number")
    name = serializers.CharField(source="team.name")
    points = serializers.FloatField()


class TeamMatchSerializer(WithoutNullsSerializer[TeamPairing]):
    omitted_when_null = ("boards",)

    teams = serializers.SerializerMethodField()
    boards = serializers.IntegerField(source="round.season.boards")

    @extend_schema_field(TeamPointsSerializer(many=True))
    def get_teams(self, match: TeamPairing) -> list[ReturnDict[str, Any]]:
        return [
            TeamPointsSerializer(TeamPoints(match.white_team, match.white_points)).data,
            TeamPointsSerializer(TeamPoints(match.black_team, match.black_points)).data,
        ]


PAIRING_PLAYERS = inline_serializer(
    "PairingPlayers", {"white": SideSerializer(), "black": SideSerializer()}
)


class PairingSerializer(WithoutNullsSerializer[Pairing]):
    omitted_when_null = ("game", "forfeit", "scheduledAt")

    id = serializers.IntegerField()
    players = serializers.SerializerMethodField()
    game = serializers.SerializerMethodField()
    forfeit = serializers.SerializerMethodField()
    scheduledAt = EpochMillisecondsField(source="scheduled_time")

    @extend_schema_field(GameSerializer)
    def get_game(self, pairing: PlayerPairing) -> ReturnDict[str, Any] | None:
        game_id: str | None = pairing.game_id()
        return None if game_id is None else GameSerializer(game_id).data

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_forfeit(self, pairing: PlayerPairing) -> Literal[True] | None:
        return True if result_is_forfeit(pairing.result) else None


class LonePairingSerializer(PairingSerializer[LonePlayerPairing]):
    never_present = ("board", "teamMatch")

    @extend_schema_field(PAIRING_PLAYERS)
    def get_players(
        self, pairing: LonePlayerPairing
    ) -> dict[str, ReturnDict[str, Any]]:
        return players_of(pairing, pairing.round.season.league)


class TeamBoardSerializer(PairingSerializer[TeamPlayerPairing]):
    board = serializers.IntegerField(source="board_number")
    teamMatch = TeamMatchSerializer(source="team_pairing")

    @extend_schema_field(PAIRING_PLAYERS)
    def get_players(self, board: TeamPlayerPairing) -> dict[str, ReturnDict[str, Any]]:
        league = board.team_pairing.round.season.league
        return players_of(
            board, league, board.white_team().number, board.black_team().number
        )


def players_of(
    pairing: PlayerPairing,
    league: League,
    white_team: int | None = None,
    black_team: int | None = None,
) -> dict[str, ReturnDict[str, Any]]:
    white = Side(
        player=pairing.white,
        rating=None if pairing.white is None else pairing.white_rating_display(league),
        team=white_team,
        points=pairing.white_score(),
    )
    black = Side(
        player=pairing.black,
        rating=None if pairing.black is None else pairing.black_rating_display(league),
        team=black_team,
        points=pairing.black_score(),
    )
    return {"white": SideSerializer(white).data, "black": SideSerializer(black).data}


class RoundWithPairingsSerializer(serializers.Serializer[RoundWithPairings]):
    def to_representation(self, instance: RoundWithPairings) -> dict[str, Any]:
        return {
            **RoundSerializer(instance.round).data,
            "pairings": [
                *(TeamBoardSerializer(board).data for board in instance.team_boards),
                *(LonePairingSerializer(lone).data for lone in instance.lone_pairings),
            ],
        }


class TeamSerializer(WithoutNullsSerializer[Team]):
    number = serializers.IntegerField()
    name = serializers.CharField()


class GameSideSerializer(WithoutNullsSerializer[GameSide]):
    omitted_when_null = ("user", "rating", "team", "points")

    user = UserSerializer(source="player")
    rating = serializers.IntegerField()
    team = TeamSerializer()
    points = serializers.FloatField()


class GamePlayersSerializer(serializers.Serializer[PlayedGame]):
    white = GameSideSerializer()
    black = GameSideSerializer()


class PlayedGameSerializer(WithoutNullsSerializer[PlayedGame]):
    omitted_when_null = ("board", "scheduledAt", "forfeit")

    name = serializers.SerializerMethodField()
    id = serializers.CharField()
    url = serializers.SerializerMethodField()
    league = serializers.CharField(source="round.season.league.tag")
    season = serializers.CharField(source="round.season.tag")
    round = serializers.IntegerField(
        source="round.number", help_text="The `number` of the round, not its `id`."
    )
    board = serializers.IntegerField()
    scheduledAt = EpochMillisecondsField(source="scheduled_at")
    forfeit = serializers.BooleanField()
    players = GamePlayersSerializer(source="*")

    def get_name(self, game: PlayedGame) -> str:
        return f"{season_name(game.round.season)}/games/{game.id}"

    def get_url(self, game: PlayedGame) -> str:
        url: str = get_gamelink_from_gameid(game.id)
        return url


class GamesPageSerializer(WithoutNullsSerializer[GamesPage]):
    omitted_when_null = ("nextPageToken",)

    games = serializers.SerializerMethodField()
    nextPageToken = serializers.SerializerMethodField(method_name="next_page_token")

    @extend_schema_field(PlayedGameSerializer(many=True))
    def get_games(self, page: GamesPage) -> list[dict[str, Any]]:
        game = PlayedGameSerializer()
        return [game.to_representation(played) for played in page.games]

    def next_page_token(self, page: GamesPage) -> str | None:
        position = page.next_position
        if position is None:
            return None
        return page_token(position, self.context["request"].path)
