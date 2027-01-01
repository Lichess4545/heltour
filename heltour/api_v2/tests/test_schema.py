import json
from io import StringIO
from typing import Any

import jsonschema  # type: ignore[import-untyped]
from django.core.management import call_command
from django.test import SimpleTestCase

from heltour.api_v2.tests.testutils import PATH_PARAMETER, openapi, validate
from heltour.api_v2.urls import endpoints

LONE_PAIRING = {"id": 1, "players": {"white": {}, "black": {}}}
TEAM_BOARD = {**LONE_PAIRING, "board": 1, "teamMatch": {"teams": []}}


class SchemaTestCase(SimpleTestCase):
    def test_the_schema_documents_every_endpoint_without_warnings(self) -> None:
        dumped = StringIO()
        call_command(
            "spectacular",
            "--format=openapi-json",
            "--validate",
            "--fail-on-warn",
            stdout=dumped,
        )
        routes = {
            "/api/v2/" + PATH_PARAMETER.sub(r"{\1}", str(endpoint.pattern))
            for endpoint in endpoints
        }
        self.assertEqual(set(json.loads(dumped.getvalue())["paths"]), routes)

    def test_the_schema_and_the_docs_answer_without_an_api_key(self) -> None:
        self.assertEqual(self.client.get("/api/v2/schema/").status_code, 200)
        self.assertContains(self.client.get("/api/v2/docs/"), '"/api/v2/schema/"')

    def test_every_endpoint_documents_the_answer_to_an_unknown_api_key(self) -> None:
        for path, operations in openapi()["paths"].items():
            for method, operation in operations.items():
                with self.subTest(f"{method} {path}"):
                    self.assertIn("401", operation["responses"])

    def test_every_documented_body_has_examples_that_match_its_schema(self) -> None:
        for path, operations in openapi()["paths"].items():
            for method, operation in operations.items():
                bodies = {"request": operation.get("requestBody", {})}
                bodies.update(operation["responses"])
                for name, body in bodies.items():
                    if "content" not in body:
                        continue
                    with self.subTest(f"{method} {path} {name}"):
                        content = body["content"]["application/json"]
                        for example in content["examples"].values():
                            validate(example["value"], content["schema"])

    def test_unlinking_a_chat_account_takes_the_same_body_as_linking_it(self) -> None:
        paths = openapi()["paths"]
        chat_account = paths["/api/v2/players/{lichess_username}/chat-account/"]
        self.assertEqual(
            chat_account["delete"].get("requestBody"),
            chat_account["put"]["requestBody"],
        )


class PairingSchemaTestCase(SimpleTestCase):
    def _is_valid(self, pairing: dict[str, Any]) -> bool:
        components = openapi()["components"]
        schema = {**components["schemas"]["Pairing"], "components": components}
        valid: bool = jsonschema.Draft202012Validator(schema).is_valid(pairing)
        return valid

    def test_a_lone_pairing_and_a_team_board_are_valid(self) -> None:
        self.assertTrue(self._is_valid(LONE_PAIRING))
        self.assertTrue(self._is_valid(TEAM_BOARD))

    def test_a_team_board_without_its_board_or_its_match_is_not_valid(self) -> None:
        for field in ("board", "teamMatch"):
            with self.subTest(missing=field):
                incomplete = {**TEAM_BOARD}
                del incomplete[field]
                self.assertFalse(self._is_valid(incomplete))
