from collections.abc import Callable
from typing import Any

from drf_spectacular.extensions import (
    OpenApiAuthenticationExtension,
    OpenApiSerializerExtension,
)
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import (
    Direction,
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    PolymorphicProxySerializer,
    extend_schema_serializer,
)
from rest_framework import serializers

from heltour.api_v2.serializers import (
    LeagueSerializer,
    LonePairingSerializer,
    RoundSerializer,
    TeamBoardSerializer,
)

API_V2 = "/api/v2/"
SLUG = "^[-a-zA-Z0-9_]+$"

Endpoint = tuple[str, str, str, Callable[..., Any]]


def api_v2_only(endpoints: list[Endpoint], **kwargs: Any) -> list[Endpoint]:
    return [endpoint for endpoint in endpoints if endpoint[0].startswith(API_V2)]


def document_delete_body(result: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    """drf-spectacular leaves out the request body of every DELETE."""
    chat_account = result["paths"]["/api/v2/players/{lichess_username}/chat-account/"]
    chat_account["delete"]["requestBody"] = chat_account["put"]["requestBody"]
    return result


class ApiKeyScheme(OpenApiAuthenticationExtension):
    target_class = "heltour.api_v2.authentication.ApiKeyAuthentication"
    name = "ApiKey"

    def get_security_definition(self, auto_schema: AutoSchema) -> dict[str, str]:
        return {
            "type": "apiKey",
            "in": "header",
            "name": "Authorization",
            "description": "Send `Token <secret>` with the secret of an API key.",
        }


class WithoutNullsSchema(OpenApiSerializerExtension):
    target_class = "heltour.api_v2.serializers.WithoutNullsSerializer"
    match_subclasses = True

    def map_serializer(
        self, auto_schema: AutoSchema, direction: Direction
    ) -> dict[str, Any]:
        schema: dict[str, Any] = auto_schema._map_serializer(
            self.target, direction, bypass_extensions=True
        )
        omitted = self.target.omitted_when_null
        for name in omitted:
            schema["properties"][name].pop("nullable", None)
        if self.target.never_present:
            schema["not"] = {
                "anyOf": [{"required": [name]} for name in self.target.never_present]
            }
        required = [name for name in schema.get("required", []) if name not in omitted]
        if required:
            return {**schema, "required": required}
        return {key: value for key, value in schema.items() if key != "required"}


@extend_schema_serializer(component_name="LeagueWithRounds")
class LeagueWithRoundsSchema(LeagueSerializer):
    rounds = RoundSerializer(many=True)


@extend_schema_serializer(component_name="RoundWithPairings")
class RoundWithPairingsSchema(RoundSerializer):
    pairings = PolymorphicProxySerializer(
        component_name="Pairing",
        serializers=[TeamBoardSerializer, LonePairingSerializer],
        resource_type_field_name=None,
        many=True,
    )


class ErrorSerializer(serializers.Serializer[None]):
    detail = serializers.CharField()


def error(description: str, detail: str) -> OpenApiResponse:
    example = OpenApiExample("Error", value={"detail": detail})
    return OpenApiResponse(ErrorSerializer, description, examples=[example])


INVALID = OpenApiResponse(
    {
        "type": "object",
        "additionalProperties": {"type": "array", "items": {"type": "string"}},
    },
    description="A field is invalid. Each invalid field maps to its messages.",
)
UNAUTHENTICATED = error(
    "The API key is missing or unknown.",
    "Authentication credentials were not provided.",
)
UNKNOWN_KEY = error(
    "The request has an unknown API key. This endpoint needs no key.",
    "Incorrect authentication credentials.",
)
FORBIDDEN = error(
    "The API key lacks the permission.",
    "You do not have permission to perform this action.",
)
NOT_FOUND = error("No record matches.", "Not found.")
AMBIGUOUS = error("More than one record matches.", "More than one record matches.")
AVAILABILITY_LOCKED = error(
    "The round is over, or the player has a red card or a scheduled game.",
    "The player has a scheduled game in the round.",
)
ASSIGNMENT_REFUSED = error(
    "The round is over, or the player cannot take the board.",
    "The player is not an alternate for the board.",
)
UPDATE_REFUSED = error(
    "More than one pairing matches, `strict` refuses the update, or a result or a "
    "confirmation would count for the wrong player.",
    "The pairing has the colors the other way around.",
)

LEAGUE = OpenApiParameter(
    "league",
    str,
    OpenApiParameter.PATH,
    pattern=SLUG,
    description="The tag of a league.",
)
LEAGUE_OR_ANY = OpenApiParameter(
    "league",
    str,
    OpenApiParameter.PATH,
    pattern=SLUG,
    description="The tag of a league, or `-` for every league.",
)
SEASON_OR_ANY = OpenApiParameter(
    "season",
    str,
    OpenApiParameter.PATH,
    pattern=SLUG,
    description="The tag of a season, or `-` for every active season.",
)
ROUND_ID = OpenApiParameter(
    "round_id",
    int,
    OpenApiParameter.PATH,
    description="The `id` of a round, not its `number`.",
)
