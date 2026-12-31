from collections.abc import Callable
from typing import Any

from drf_spectacular.extensions import (
    OpenApiAuthenticationExtension,
    OpenApiSerializerExtension,
)
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import (
    Direction,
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


INVALID = OpenApiResponse(
    {
        "type": "object",
        "additionalProperties": {"type": "array", "items": {"type": "string"}},
    },
    description="A field is invalid. Each invalid field maps to its messages.",
)
UNAUTHENTICATED = OpenApiResponse(
    ErrorSerializer, description="The API key is missing or unknown."
)
FORBIDDEN = OpenApiResponse(
    ErrorSerializer, description="The API key lacks the permission."
)
NOT_FOUND = OpenApiResponse(ErrorSerializer, description="No record matches.")
AMBIGUOUS = OpenApiResponse(
    ErrorSerializer, description="More than one record matches."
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
    description="The tag of a season, or `-` for every season.",
)
