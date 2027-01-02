from typing import Any, TypeVar

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from heltour.api_v2 import examples, selectors, services
from heltour.api_v2.permissions import (
    CanAssignAlternates,
    CanFindPlayersByEmail,
    CanLinkChatAccounts,
    CanRecordPlayerContact,
    CanSetPlayerAvailability,
    CanUpdatePairings,
)
from heltour.api_v2.schema import (
    AMBIGUOUS,
    ASSIGNMENT_REFUSED,
    AVAILABILITY_LOCKED,
    FORBIDDEN,
    INVALID,
    LEAGUE,
    LEAGUE_OR_ANY,
    NOT_FOUND,
    ROUND_ID,
    SEASON_OR_ANY,
    UNAUTHENTICATED,
    UNKNOWN_KEY,
    UPDATE_REFUSED,
    LeagueWithRoundsSchema,
    RoundWithPairingsSchema,
    error,
)
from heltour.api_v2.serializers import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ActiveQuerySerializer,
    AlternateAssignmentSerializer,
    ChatAccountSerializer,
    ChatUserIdSerializer,
    EmailSerializer,
    GamesPageSerializer,
    LeaguesSerializer,
    LeagueWithRoundsSerializer,
    PageQuerySerializer,
    PairingUpdateSerializer,
    PlayedGameSerializer,
    PlayerAvailabilitySerializer,
    PlayerContactSerializer,
    PlayersSerializer,
    RoundsSerializer,
    RoundWithPairingsSerializer,
    SeasonSerializer,
    SeasonsSerializer,
    UpdatedPairingSerializer,
    UpdatedPairingsSerializer,
    UserSerializer,
)
from heltour.tournament.api import (
    assign_alternate_to_board,
    record_player_contact,
    set_player_availability,
    update_matching_pairing,
)
from heltour.tournament.models import Player, PlayerPairing

Found = TypeVar("Found")

ANY = "-"


class Ambiguous(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "More than one record matches."
    default_code = "ambiguous"


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT


CONFLICTS = {
    "round_over": "The round is over.",
    "player_red_card": "The player has a red card.",
    "scheduled_game": "The player has a scheduled game in the round.",
    "not_an_alternate": "The player is not an alternate for the board.",
    "ambiguous": "More than one pairing matches.",
    "colors_reversed": "The pairing has the colors the other way around.",
    "game_link_conflict": "The pairing has another game link.",
    "result_already_set": "The pairing has another result.",
}


class PublicView(APIView):
    permission_classes = (AllowAny,)


class LeaguesView(PublicView):
    @extend_schema(
        operation_id="listLeagues",
        tags=["Leagues"],
        examples=examples.LEAGUES,
        summary="List the leagues",
        description="Without `active`, the list holds every league.",
        parameters=[ActiveQuerySerializer],
        responses={200: LeaguesSerializer, 400: INVALID, 401: UNKNOWN_KEY},
        auth=[],
    )
    def get(self, request: Request) -> Response:
        leagues = selectors.leagues(active_filter(request))
        return Response(LeaguesSerializer(leagues).data)


class LeagueView(PublicView):
    @extend_schema(
        operation_id="getLeague",
        tags=["Leagues"],
        examples=examples.LEAGUE,
        summary="Get a league with its rounds",
        description="The rounds are the rounds with published pairings.",
        responses={
            200: LeagueWithRoundsSchema,
            401: UNKNOWN_KEY,
            404: NOT_FOUND,
        },
        auth=[],
    )
    def get(self, request: Request, tag: str) -> Response:
        league = found(selectors.league_with_rounds(tag))
        return Response(LeagueWithRoundsSerializer(league).data)


class RoundsView(PublicView):
    @extend_schema(
        operation_id="listRounds",
        tags=["Rounds"],
        examples=examples.ROUNDS,
        summary="List the rounds of a league",
        description=(
            "The list holds the rounds with published pairings. "
            "Without `active`, it holds the rounds of every season."
        ),
        parameters=[ActiveQuerySerializer],
        responses={
            200: RoundsSerializer,
            400: INVALID,
            401: UNKNOWN_KEY,
            404: NOT_FOUND,
        },
        auth=[],
    )
    def get(self, request: Request, tag: str) -> Response:
        league = found(selectors.league(tag))
        rounds = selectors.rounds_of(league, active_filter(request))
        return Response(RoundsSerializer(rounds).data)


class RoundView(PublicView):
    @extend_schema(
        operation_id="getRound",
        tags=["Rounds"],
        examples=examples.ROUND,
        summary="Get a round with its pairings",
        parameters=[ROUND_ID],
        responses={
            200: RoundWithPairingsSchema,
            401: UNKNOWN_KEY,
            404: NOT_FOUND,
        },
        auth=[],
    )
    def get(self, request: Request, tag: str, round_id: int) -> Response:
        round_ = found(selectors.round_with_pairings(tag, round_id))
        return Response(RoundWithPairingsSerializer(round_).data)


class SeasonsView(PublicView):
    @extend_schema(
        operation_id="listSeasons",
        tags=["Seasons"],
        examples=examples.SEASONS,
        summary="List the active seasons",
        description="The list holds the newest season first.",
        parameters=[LEAGUE_OR_ANY],
        responses={200: SeasonsSerializer, 401: UNKNOWN_KEY, 404: NOT_FOUND},
        auth=[],
    )
    def get(self, request: Request, league: str) -> Response:
        league_tag = named(league)
        if league_tag is not None:
            found(selectors.league(league_tag))
        return Response(SeasonsSerializer(selectors.seasons(league_tag)).data)


class SeasonView(PublicView):
    @extend_schema(
        operation_id="getSeason",
        tags=["Seasons"],
        examples=examples.SEASON,
        summary="Get an active season",
        responses={200: SeasonSerializer, 401: UNKNOWN_KEY, 404: NOT_FOUND},
        auth=[],
    )
    def get(self, request: Request, league: str, season: str) -> Response:
        return Response(SeasonSerializer(found(selectors.season(league, season))).data)


class GamesView(PublicView):
    @extend_schema(
        operation_id="listGames",
        tags=["Games"],
        examples=examples.GAMES,
        summary="List the games of active seasons",
        description=(
            "A page holds at most `pageSize` games. A `pageSize` of 0 asks for "
            f"{DEFAULT_PAGE_SIZE} games, and a page never holds more than "
            f"{MAX_PAGE_SIZE} games. The `nextPageToken` of a page is the "
            "`pageToken` of the next page, and the last page has no `nextPageToken`. "
            "A page token works only on the list that gave it, so the league and "
            "the season must stay the same. The `pageSize` may change."
        ),
        parameters=[LEAGUE_OR_ANY, SEASON_OR_ANY, PageQuerySerializer],
        responses={
            200: GamesPageSerializer,
            400: INVALID,
            401: UNKNOWN_KEY,
            404: NOT_FOUND,
        },
        auth=[],
    )
    def get(self, request: Request, league: str, season: str) -> Response:
        query = PageQuerySerializer(
            data=request.query_params, context={"request": request}
        )
        query.is_valid(raise_exception=True)
        position: int = query.validated_data["pageToken"]
        size: int = query.validated_data["pageSize"]
        league_tag, season_tag = named(league), named(season)
        if not selectors.seasons_exist(league_tag, season_tag):
            raise NotFound
        page = selectors.games_page(league_tag, season_tag, position, size)
        return Response(GamesPageSerializer(page, context={"request": request}).data)


class GameView(PublicView):
    @extend_schema(
        operation_id="getGame",
        tags=["Games"],
        examples=examples.GAME,
        summary="Get a game of an active season",
        description="The `game` is the lichess id of the game.",
        responses={
            200: PlayedGameSerializer,
            401: UNKNOWN_KEY,
            404: NOT_FOUND,
            409: AMBIGUOUS,
        },
        auth=[],
    )
    def get(self, request: Request, league: str, season: str, game: str) -> Response:
        try:
            played = found(selectors.game(league, season, game))
        except PlayerPairing.MultipleObjectsReturned as ambiguous:
            raise Ambiguous from ambiguous
        return Response(PlayedGameSerializer(played).data)


class PlayerByEmailView(APIView):
    permission_classes = (IsAuthenticated, CanFindPlayersByEmail)

    @extend_schema(
        operation_id="findPlayerByEmail",
        tags=["Players"],
        examples=examples.PLAYER_BY_EMAIL,
        summary=(
            "Find the player with an email address. This is used only to link "
            "your chat account with your lichess account when you first sign in."
        ),
        description=(
            "The API key needs the `tournament.find_player_by_email` permission."
        ),
        request=EmailSerializer,
        responses={
            200: UserSerializer,
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            404: NOT_FOUND,
            409: AMBIGUOUS,
        },
    )
    def post(self, request: Request) -> Response:
        body = EmailSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        email: str = body.validated_data["email"]
        try:
            player = found(selectors.player_with_email(email))
        except Player.MultipleObjectsReturned as ambiguous:
            raise Ambiguous from ambiguous
        return Response(UserSerializer(player).data)


class ChatAccountView(APIView):
    permission_classes = (IsAuthenticated, CanLinkChatAccounts)

    @extend_schema(
        operation_id="getChatAccount",
        tags=["Players"],
        examples=examples.CHAT_ACCOUNT,
        summary="Get the chat account of a player",
        description=(
            "The API key needs the `tournament.link_chat_account` permission. "
            "A player without a chat account has no `chatUserId`."
        ),
        responses={
            200: ChatAccountSerializer,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            404: NOT_FOUND,
        },
    )
    def get(self, request: Request, lichess_username: str) -> Response:
        player = found(selectors.player(lichess_username))
        return Response(ChatAccountSerializer(player).data)

    @extend_schema(
        operation_id="linkChatAccount",
        tags=["Players"],
        examples=examples.LINK_CHAT_ACCOUNT,
        summary="Link a chat account to a player",
        description=(
            "The API key needs the `tournament.link_chat_account` permission. "
            "The request creates the player when no player has the username."
        ),
        request=ChatUserIdSerializer,
        responses={
            200: ChatAccountSerializer,
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            409: OpenApiResponse(
                ChatAccountSerializer,
                description="The player keeps the other chat account they have.",
            ),
        },
    )
    def put(self, request: Request, lichess_username: str) -> Response:
        chat_user_id = chat_user_id_in(request.data)
        player = services.link_chat_account(lichess_username, chat_user_id)
        if player.slack_user_id != chat_user_id:
            return chat_account(player, status.HTTP_409_CONFLICT)
        return chat_account(player, status.HTTP_200_OK)

    @extend_schema(
        operation_id="unlinkChatAccount",
        tags=["Players"],
        examples=examples.UNLINK_CHAT_ACCOUNT,
        summary="Unlink a chat account from a player",
        description=(
            "The API key needs the `tournament.link_chat_account` permission. "
            "The request needs a JSON body that names the linked account, "
            'such as `{"chatUserId": "U123"}`.'
        ),
        request=ChatUserIdSerializer,
        responses={
            204: OpenApiResponse(description="The player has no chat account."),
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            404: NOT_FOUND,
            409: OpenApiResponse(
                ChatAccountSerializer,
                description="The player keeps the other chat account they have.",
            ),
        },
    )
    def delete(self, request: Request, lichess_username: str) -> Response:
        chat_user_id = chat_user_id_in(request.data)
        player = found(services.unlink_chat_account(lichess_username, chat_user_id))
        if player.slack_user_id:
            return chat_account(player, status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PlayersByChatUserView(APIView):
    permission_classes = (IsAuthenticated, CanLinkChatAccounts)

    @extend_schema(
        operation_id="listPlayersByChatUser",
        tags=["Players"],
        examples=examples.PLAYERS_BY_CHAT_USER,
        summary="List the players linked to a chat account",
        description=(
            "The API key needs the `tournament.link_chat_account` permission."
        ),
        responses={
            200: PlayersSerializer,
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
        },
    )
    def get(self, request: Request, chat_user_id: str) -> Response:
        valid = chat_user_id_in({"chatUserId": chat_user_id})
        return Response(PlayersSerializer(selectors.players_linked_to(valid)).data)


class PlayerContactView(APIView):
    permission_classes = (IsAuthenticated, CanRecordPlayerContact)

    @extend_schema(
        operation_id="recordContact",
        tags=["Management"],
        examples=examples.PLAYER_CONTACT,
        summary="Record that a player messaged their opponent",
        description=(
            "The API key needs the `tournament.record_player_contact` permission. "
            "The request updates each pairing between the two players in the active "
            "rounds. When there is none, `updated` is 0."
        ),
        request=PlayerContactSerializer,
        responses={
            200: UpdatedPairingsSerializer,
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
        },
    )
    def post(self, request: Request) -> Response:
        body = PlayerContactSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        contact = body.validated_data
        updated = record_player_contact(contact["sender"], contact["recipient"])
        return Response(UpdatedPairingsSerializer({"updated": updated}).data)


class PlayerAvailabilityView(APIView):
    permission_classes = (IsAuthenticated, CanSetPlayerAvailability)

    @extend_schema(
        operation_id="setPlayerAvailability",
        tags=["Management"],
        examples=examples.PLAYER_AVAILABILITY,
        summary="Set whether a player is available for a round",
        description=(
            "The API key needs the `tournament.set_player_availability` permission."
        ),
        parameters=[LEAGUE],
        request=PlayerAvailabilitySerializer,
        responses={
            204: OpenApiResponse(description="The availability is set."),
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            404: error(
                "No round matches, or the player is not in the season.", "Not found."
            ),
            409: AVAILABILITY_LOCKED,
        },
    )
    def post(self, request: Request, league: str) -> Response:
        body = PlayerAvailabilitySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        wanted = body.validated_data
        problem = set_player_availability(
            league,
            wanted.get("season"),
            wanted.get("round"),
            wanted["player"],
            wanted["available"],
        )
        return no_content_unless(problem)


class AlternateAssignmentView(APIView):
    permission_classes = (IsAuthenticated, CanAssignAlternates)

    @extend_schema(
        operation_id="assignAlternate",
        tags=["Management"],
        examples=examples.ALTERNATE_ASSIGNMENT,
        summary="Assign an alternate to a board of a team",
        description=(
            "The API key needs the `tournament.assign_alternate` permission. "
            "The player must be an alternate for the board, or a member of the team "
            "on that board or a lower one. The player replaces whoever has the board "
            "in the round, also in a pairing that exists already."
        ),
        parameters=[LEAGUE],
        request=AlternateAssignmentSerializer,
        responses={
            204: OpenApiResponse(description="The player has the board."),
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            404: error("No round, team or player matches.", "Not found."),
            409: ASSIGNMENT_REFUSED,
        },
    )
    def post(self, request: Request, league: str) -> Response:
        body = AlternateAssignmentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        wanted = body.validated_data
        problem = assign_alternate_to_board(
            league,
            wanted.get("season"),
            wanted.get("round"),
            wanted["team"],
            wanted["board"],
            wanted["player"],
        )
        return no_content_unless(problem)


class PairingUpdateView(APIView):
    permission_classes = (IsAuthenticated, CanUpdatePairings)

    @extend_schema(
        operation_id="amendPairing",
        tags=["Management"],
        examples=examples.PAIRING_UPDATE,
        summary="Amend the pairing of two players",
        description=(
            "The API key needs the `tournament.update_pairing` permission. "
            "The request finds the pairing in the active rounds and changes only the "
            "fields it holds.\n\n"
            "When no pairing has the given colors, the request also finds one with "
            "the colors swapped, unless `strict` is `true`. The answer then has a "
            "`reversed` of `true`. With swapped colors, a request that holds "
            "`result`, `whiteConfirmed` or `blackConfirmed` changes nothing and "
            "gets a 409, because these fields would count for the wrong player.\n\n"
            "When the pairing is marked as played with reversed colors, it is the "
            "other way around for `result`: it needs the swapped colors, and gets a "
            "409 with the colors of the pairing."
        ),
        parameters=[LEAGUE],
        request=PairingUpdateSerializer,
        responses={
            200: UpdatedPairingSerializer,
            400: INVALID,
            401: UNAUTHENTICATED,
            403: FORBIDDEN,
            404: NOT_FOUND,
            409: UPDATE_REFUSED,
        },
    )
    def post(self, request: Request, league: str) -> Response:
        body = PairingUpdateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        wanted = body.validated_data
        update = update_matching_pairing(
            league_tag=league,
            season_tag=wanted.get("season"),
            white=wanted["white"],
            black=wanted["black"],
            strict=wanted["strict"],
            game_link=wanted.get("gameLink"),
            result=wanted.get("result"),
            scheduled_time=wanted.get("scheduledAt"),
            white_confirmed=wanted.get("whiteConfirmed"),
            black_confirmed=wanted.get("blackConfirmed"),
            refuse_sides_when_reversed=True,
        )
        if isinstance(update, str):
            raise refusal(update)
        return Response(UpdatedPairingSerializer(update).data)


def no_content_unless(problem: str | None) -> Response:
    if problem is not None:
        raise refusal(problem)
    return Response(status=status.HTTP_204_NO_CONTENT)


def refusal(problem: str) -> APIException:
    return Conflict(CONFLICTS[problem]) if problem in CONFLICTS else NotFound()


def chat_user_id_in(data: Any) -> str:
    body = ChatUserIdSerializer(data=data)
    body.is_valid(raise_exception=True)
    chat_user_id: str = body.validated_data["chatUserId"]
    return chat_user_id


def chat_account(player: Player, status_code: int) -> Response:
    return Response(ChatAccountSerializer(player).data, status=status_code)


def active_filter(request: Request) -> bool | None:
    query = ActiveQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    active: bool | None = query.validated_data["active"]
    return active


def named(tag: str) -> str | None:
    return None if tag == ANY else tag


def found(value: Found | None) -> Found:
    if value is None:
        raise NotFound
    return value
