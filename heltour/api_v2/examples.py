"""Realistic bodies for the API documentation. The tests check them."""

from typing import Any

from drf_spectacular.utils import OpenApiExample


def response(name: str, value: Any, status: int = 200) -> OpenApiExample:
    return OpenApiExample(
        name, value=value, response_only=True, status_codes=[str(status)]
    )


def invalid(field: str, message: str) -> OpenApiExample:
    return response("Invalid field", {field: [message]}, 400)


TEAM_LEAGUE = {
    "tag": "team4545",
    "name": "Team 4545",
    "competitorType": "team",
    "timeControl": {"initial": 2700, "increment": 45},
    "variant": "standard",
    "rated": True,
    "active": True,
}
LONE_LEAGUE = {
    "tag": "lonewolf",
    "name": "Lone Wolf",
    "competitorType": "lone",
    "timeControl": {"initial": 1800, "increment": 30},
    "variant": "standard",
    "rated": True,
    "active": True,
}

TEAM_SEASON = {
    "name": "leagues/team4545/seasons/42",
    "tag": "42",
    "title": "Season 42",
    "league": "team4545",
    "rounds": 8,
    "boards": 2,
    "startsAt": 1792972800000,
    "completed": False,
}
LONE_SEASON = {
    "name": "leagues/lonewolf/seasons/31",
    "tag": "31",
    "title": "Season 31",
    "league": "lonewolf",
    "rounds": 11,
    "startsAt": 1792972800000,
    "completed": False,
}

ACTIVE_ROUND = {
    "id": 812,
    "season": "42",
    "number": 2,
    "startsAt": 1793577600000,
    "endsAt": 1794182400000,
    "pairingsPublished": True,
    "completed": False,
    "active": True,
}
COMPLETED_ROUND = {
    "id": 811,
    "season": "42",
    "number": 1,
    "startsAt": 1792972800000,
    "endsAt": 1793577600000,
    "pairingsPublished": True,
    "completed": True,
    "active": False,
}
ALL_ROUNDS = [ACTIVE_ROUND, COMPLETED_ROUND]

ALICE = {"name": "Alice", "id": "alice"}
BOB = {"name": "Bob", "id": "bob"}
CAROL = {"name": "Carol", "id": "carol"}
DAVE = {"name": "Dave", "id": "dave"}
GAME_LINK = {"id": "abcd1234", "url": "https://lichess.org/game/abcd1234"}

TEAM_MATCH = {
    "teams": [
        {"number": 7, "name": "Knight Owls", "points": 1.0},
        {"number": 12, "name": "Rook and Roll", "points": 0.0},
    ],
    "boards": 2,
}
TEAM_BOARDS = [
    {
        "id": 90210,
        "players": {
            "white": {"user": ALICE, "rating": 1720, "points": 1.0, "team": 7},
            "black": {"user": BOB, "rating": 1695, "points": 0.0, "team": 12},
        },
        "game": GAME_LINK,
        "scheduledAt": 1793644200000,
        "board": 1,
        "teamMatch": TEAM_MATCH,
    },
    {
        "id": 90211,
        "players": {
            "white": {"user": CAROL, "rating": 1580, "team": 12},
            "black": {"user": DAVE, "rating": 1602, "team": 7},
        },
        "scheduledAt": 1793901600000,
        "board": 2,
        "teamMatch": TEAM_MATCH,
    },
]
LONE_PAIRINGS = [
    {
        "id": 70310,
        "players": {
            "white": {"user": ALICE, "rating": 1720, "points": 0.5},
            "black": {"user": BOB, "rating": 1695, "points": 0.5},
        },
        "game": GAME_LINK,
        "scheduledAt": 1793644200000,
    },
    {
        "id": 70311,
        "players": {
            "white": {"user": CAROL, "rating": 1580, "points": 0.0},
            "black": {"user": DAVE, "rating": 1602, "points": 1.0},
        },
        "forfeit": True,
    },
]

TEAM_GAME = {
    "name": "leagues/team4545/seasons/42/games/abcd1234",
    **GAME_LINK,
    "league": "team4545",
    "season": "42",
    "round": 2,
    "board": 1,
    "scheduledAt": 1793644200000,
    "players": {
        "white": {
            "user": ALICE,
            "rating": 1720,
            "team": {"number": 7, "name": "Knight Owls"},
            "points": 1.0,
        },
        "black": {
            "user": BOB,
            "rating": 1695,
            "team": {"number": 12, "name": "Rook and Roll"},
            "points": 0.0,
        },
    },
}
LONE_GAME = {
    "name": "leagues/lonewolf/seasons/31/games/efgh5678",
    "id": "efgh5678",
    "url": "https://lichess.org/game/efgh5678",
    "league": "lonewolf",
    "season": "31",
    "round": 2,
    "scheduledAt": 1793901600000,
    "players": {
        "white": {"user": CAROL, "rating": 1580, "points": 0.5},
        "black": {"user": DAVE, "rating": 1602, "points": 0.5},
    },
}

INVALID_ACTIVE = invalid("active", "Must be a valid boolean.")
INVALID_CHAT_USER = invalid("chatUserId", "Enter a Zulip user id.")
LINKED = response("Linked", {**ALICE, "chatUserId": "U123"})
LINKED_ELSEWHERE = response("Other account", {**ALICE, "chatUserId": "U456"}, 409)

LEAGUES = [response("Leagues", {"leagues": [TEAM_LEAGUE, LONE_LEAGUE]}), INVALID_ACTIVE]
LEAGUE = [response("League", {**TEAM_LEAGUE, "rounds": ALL_ROUNDS})]
ROUNDS = [response("Rounds", {"rounds": ALL_ROUNDS}), INVALID_ACTIVE]
ROUND = [
    response("Team league", {**ACTIVE_ROUND, "pairings": TEAM_BOARDS}),
    response(
        "Lone league",
        {**ACTIVE_ROUND, "id": 640, "season": "31", "pairings": LONE_PAIRINGS},
    ),
]
SEASONS = [response("Seasons", {"seasons": [TEAM_SEASON, LONE_SEASON]})]
SEASON = [response("Team league", TEAM_SEASON), response("Lone league", LONE_SEASON)]
GAMES = [
    response(
        "Games",
        {"games": [TEAM_GAME, LONE_GAME], "nextPageToken": "wlyfjUen1i_1v4ToIsLtrg"},
    ),
    invalid("pageToken", "Enter a valid page token."),
]
GAME = [response("Team league", TEAM_GAME), response("Lone league", LONE_GAME)]
PLAYER_BY_EMAIL = [
    OpenApiExample("Email", value={"email": "alice@example.com"}, request_only=True),
    response("Player", ALICE),
    invalid("email", "Enter a valid email address."),
]
CHAT_ACCOUNT = [LINKED, response("Not linked", ALICE)]
LINK_CHAT_ACCOUNT = [
    OpenApiExample("Chat user", value={"chatUserId": "U123"}, request_only=True),
    LINKED,
    INVALID_CHAT_USER,
    LINKED_ELSEWHERE,
]
UNLINK_CHAT_ACCOUNT = [INVALID_CHAT_USER, LINKED_ELSEWHERE]
PLAYERS_BY_CHAT_USER = [response("Players", {"players": [ALICE]}), INVALID_CHAT_USER]
PLAYER_CONTACT = [
    OpenApiExample(
        "Contact", value={"sender": "Alice", "recipient": "Bob"}, request_only=True
    ),
    response("Opponents", {"updated": 1}),
    response("Not opponents", {"updated": 0}),
    invalid("recipient", "This field is required."),
]
PLAYER_AVAILABILITY = [
    OpenApiExample(
        "Next round",
        value={"player": "Alice", "available": False},
        request_only=True,
    ),
    OpenApiExample(
        "Given round",
        value={"season": "42", "round": 3, "player": "Alice", "available": False},
        request_only=True,
    ),
    invalid("available", "This field is required."),
]
ALTERNATE_ASSIGNMENT = [
    OpenApiExample(
        "Next round",
        value={"team": 7, "board": 2, "player": "Carol"},
        request_only=True,
    ),
    OpenApiExample(
        "Given round",
        value={
            "season": "42",
            "round": 3,
            "team": 7,
            "board": 2,
            "player": "Carol",
        },
        request_only=True,
    ),
    invalid("team", "This field is required."),
]
PAIRING_UPDATE = [
    OpenApiExample(
        "Finished game",
        value={
            "white": "Alice",
            "black": "Bob",
            "strict": True,
            "gameLink": GAME_LINK["url"],
            "result": "1-0",
        },
        request_only=True,
    ),
    OpenApiExample(
        "Scheduled game",
        value={"white": "Alice", "black": "Bob", "scheduledAt": 1793644200000},
        request_only=True,
    ),
    response(
        "Updated",
        {
            "id": 90210,
            "white": ALICE,
            "black": BOB,
            "reversed": False,
            "gameLinkChanged": True,
            "resultChanged": True,
        },
    ),
    invalid("gameLink", "Enter the link of a lichess game."),
]
