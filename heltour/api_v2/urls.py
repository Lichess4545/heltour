from django.urls import path

from heltour.api_v2 import views

app_name = "api_v2"

urlpatterns = [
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
        "players/by-email/",
        views.PlayerByEmailView.as_view(),
        name="player_by_email",
    ),
]
