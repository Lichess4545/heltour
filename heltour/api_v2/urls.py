from django.urls import path
from django.views.generic import TemplateView
from drf_spectacular.views import SpectacularAPIView

from heltour.api_v2 import views

app_name = "api_v2"

endpoints = [
    path("leagues/", views.LeaguesView.as_view(), name="leagues"),
    path("leagues/<slug:tag>/", views.LeagueView.as_view(), name="league"),
    path("leagues/<slug:tag>/rounds/", views.RoundsView.as_view(), name="rounds"),
    path(
        "leagues/<slug:tag>/rounds/<int:round_id>/",
        views.RoundView.as_view(),
        name="round",
    ),
    path(
        "leagues/<slug:league>/seasons/",
        views.SeasonsView.as_view(),
        name="seasons",
    ),
    path(
        "leagues/<slug:league>/seasons/<slug:season>/",
        views.SeasonView.as_view(),
        name="season",
    ),
    path(
        "leagues/<slug:league>/seasons/<slug:season>/games/",
        views.GamesView.as_view(),
        name="games",
    ),
    path(
        "leagues/<slug:league>/seasons/<slug:season>/games/<slug:game>/",
        views.GameView.as_view(),
        name="game",
    ),
    path(
        "players/<slug:lichess_username>/chat-account/",
        views.ChatAccountView.as_view(),
        name="chat_account",
    ),
    path(
        "players/by-chat-user/<str:chat_user_id>/",
        views.PlayersByChatUserView.as_view(),
        name="players_by_chat_user",
    ),
    path(
        "players/by-email/",
        views.PlayerByEmailView.as_view(),
        name="player_by_email",
    ),
    path(
        "players:recordContact/",
        views.PlayerContactView.as_view(),
        name="player_contact",
    ),
    path(
        "leagues/<slug:league>:setPlayerAvailability/",
        views.PlayerAvailabilityView.as_view(),
        name="player_availability",
    ),
    path(
        "leagues/<slug:league>:assignAlternate/",
        views.AlternateAssignmentView.as_view(),
        name="alternate_assignment",
    ),
    path(
        "leagues/<slug:league>:amendPairing/",
        views.PairingUpdateView.as_view(),
        name="pairing_update",
    ),
]

urlpatterns = [
    *endpoints,
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "docs/",
        TemplateView.as_view(template_name="api_v2/docs.html"),
        name="docs",
    ),
]
