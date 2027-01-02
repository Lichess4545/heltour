import json
import re
from functools import cache
from typing import Any

import jsonschema  # type: ignore[import-untyped]
from django.contrib.auth.models import Group, Permission
from django.test import Client, TestCase
from drf_spectacular.generators import SchemaGenerator

from heltour.tournament.models import ApiKey
from heltour.tournament.tests.testutils import Shush

PATH_PARAMETER = re.compile(r"<(?:\w+:)?(\w+)>")


@cache
def openapi() -> Any:
    return SchemaGenerator().get_schema(public=True)


@cache
def components_without_extra_fields() -> dict[str, Any]:
    schemas = openapi()["components"]["schemas"]
    return {
        "schemas": {
            name: {**schema, "additionalProperties": False}
            if "properties" in schema
            else schema
            for name, schema in schemas.items()
        }
    }


def validate(body: Any, schema: dict[str, Any]) -> None:
    for components in (openapi()["components"], components_without_extra_fields()):
        jsonschema.Draft202012Validator({**schema, "components": components}).validate(
            body
        )


class DocumentedClient(Client):
    """Fails when a response doesn't match the API documentation."""

    def request(self, **request: Any) -> Any:
        response = super().request(**request)
        path = "/" + PATH_PARAMETER.sub(r"{\1}", response.resolver_match.route)
        operation = openapi()["paths"][path][request["REQUEST_METHOD"].lower()]
        documented = operation["responses"][str(response.status_code)]
        if "content" not in documented:
            assert not response.content
            return response
        schema = documented["content"]["application/json"]["schema"]
        validate(response.json(), schema)
        return response


def grant(api_key: ApiKey, codename: str) -> None:
    group, _ = Group.objects.get_or_create(name=codename)
    group.permissions.add(Permission.objects.get(codename=codename))
    api_key.groups.add(group)


class ApiV2TestCase(TestCase):
    client_class: type[Client] = DocumentedClient
    api_key: ApiKey
    permission: str | None = None

    @classmethod
    def setUpTestData(cls) -> None:
        cls.api_key = ApiKey.objects.create(name="test_key")
        if cls.permission is not None:
            grant(cls.api_key, cls.permission)

    def authorization(self, api_key: ApiKey | None = None) -> dict[str, str]:
        token = (api_key or self.api_key).secret_token
        return {"authorization": f"Token {token}"}

    def status_of(self, path: str, **query: str) -> int:
        return self.client.get(path, query, headers=self.authorization()).status_code

    def get_json(self, path: str, **query: str) -> Any:
        response = self.client.get(path, query, headers=self.authorization())
        self.assertEqual(response.status_code, 200)
        return response.json()

    def status_of_post(
        self, path: str, body: dict[str, str], api_key: ApiKey | None = None
    ) -> int:
        response = self.client.post(
            path,
            body,
            content_type="application/json",
            headers=self.authorization(api_key),
        )
        return response.status_code

    def post_json(self, path: str, body: dict[str, str]) -> Any:
        response = self.client.post(
            path, body, content_type="application/json", headers=self.authorization()
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def status_and_json_of(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        api_key: ApiKey | None = None,
    ) -> tuple[int, Any]:
        response = self.client.generic(
            method,
            path,
            "" if body is None else json.dumps(body),
            content_type="application/json",
            headers=self.authorization(api_key),
        )
        return response.status_code, response.json() if response.content else None


class PublicApiV2TestCase(ApiV2TestCase):
    def authorization(self, api_key: ApiKey | None = None) -> dict[str, str]:
        return {}


class ShushedApiV2TestCase(ApiV2TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.enterClassContext(Shush())
