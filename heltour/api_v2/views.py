from typing import Any, TypeVar

from rest_framework import status
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from heltour.api_v2 import selectors, services
from heltour.api_v2.permissions import CanFindPlayersByEmail, CanLinkChatAccounts
from heltour.api_v2.serializers import (
    ActiveQuerySerializer,
    ChatAccountSerializer,
    ChatUserIdSerializer,
    EmailSerializer,
    GamesPageSerializer,
    LeaguesSerializer,
    LeagueWithRoundsSerializer,
    PageQuerySerializer,
    PlayedGameSerializer,
    PlayersSerializer,
    RoundsSerializer,
    RoundWithPairingsSerializer,
    SeasonSerializer,
    SeasonsSerializer,
    UserSerializer,
)
from heltour.tournament.models import Player, PlayerPairing

Found = TypeVar("Found")

ANY = "-"


class Ambiguous(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "More than one record matches."
    default_code = "ambiguous"


class LeaguesView(APIView):
    def get(self, request: Request) -> Response:
        leagues = selectors.leagues(active_filter(request))
        return Response(LeaguesSerializer(leagues).data)


class LeagueView(APIView):
    def get(self, request: Request, tag: str) -> Response:
        league = found(selectors.league_with_rounds(tag))
        return Response(LeagueWithRoundsSerializer(league).data)


class RoundsView(APIView):
    def get(self, request: Request, tag: str) -> Response:
        league = found(selectors.league(tag))
        rounds = selectors.rounds_of(league, active_filter(request))
        return Response(RoundsSerializer(rounds).data)


class RoundView(APIView):
    def get(self, request: Request, tag: str, round_id: int) -> Response:
        round_ = found(selectors.round_with_pairings(tag, round_id))
        return Response(RoundWithPairingsSerializer(round_).data)


class PublicView(APIView):
    permission_classes = (AllowAny,)


class SeasonsView(PublicView):
    def get(self, request: Request, league: str) -> Response:
        league_tag = named(league)
        if league_tag is not None:
            found(selectors.league(league_tag))
        return Response(SeasonsSerializer(selectors.seasons(league_tag)).data)


class SeasonView(PublicView):
    def get(self, request: Request, league: str, season: str) -> Response:
        return Response(SeasonSerializer(found(selectors.season(league, season))).data)


class GamesView(PublicView):
    def get(self, request: Request, league: str, season: str) -> Response:
        query = PageQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        position: int = query.validated_data["pageToken"]
        size: int = query.validated_data["pageSize"]
        league_tag, season_tag = named(league), named(season)
        if not selectors.seasons_exist(league_tag, season_tag):
            raise NotFound
        page = selectors.games_page(league_tag, season_tag, position, size)
        return Response(GamesPageSerializer(page).data)


class GameView(PublicView):
    def get(self, request: Request, league: str, season: str, game: str) -> Response:
        try:
            played = found(selectors.game(league, season, game))
        except PlayerPairing.MultipleObjectsReturned as ambiguous:
            raise Ambiguous from ambiguous
        return Response(PlayedGameSerializer(played).data)


class PlayerByEmailView(APIView):
    permission_classes = (IsAuthenticated, CanFindPlayersByEmail)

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

    def get(self, request: Request, lichess_username: str) -> Response:
        player = found(selectors.player(lichess_username))
        return Response(ChatAccountSerializer(player).data)

    def put(self, request: Request, lichess_username: str) -> Response:
        chat_user_id = chat_user_id_in(request.data)
        player = services.link_chat_account(lichess_username, chat_user_id)
        if player.slack_user_id != chat_user_id:
            return chat_account(player, status.HTTP_409_CONFLICT)
        return chat_account(player, status.HTTP_200_OK)

    def delete(self, request: Request, lichess_username: str) -> Response:
        chat_user_id = chat_user_id_in(request.data)
        player = found(services.unlink_chat_account(lichess_username, chat_user_id))
        if player.slack_user_id:
            return chat_account(player, status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PlayersByChatUserView(APIView):
    permission_classes = (IsAuthenticated, CanLinkChatAccounts)

    def get(self, request: Request, chat_user_id: str) -> Response:
        valid = chat_user_id_in({"chatUserId": chat_user_id})
        return Response(PlayersSerializer(selectors.players_linked_to(valid)).data)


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
