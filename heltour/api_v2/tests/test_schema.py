import json
import re
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase

from heltour.api_v2.urls import endpoints

PATH_PARAMETER = re.compile(r"<(?:\w+:)?(\w+)>")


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
        self.assertEqual(self.client.get("/api/v2/docs/").status_code, 200)
