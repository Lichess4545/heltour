import importlib
import io
import json
import logging
import os
from datetime import timedelta
from smtplib import SMTPRecipientsRefused
from types import SimpleNamespace
from unittest.mock import Mock, patch

import structlog
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from heltour import logs
from heltour.gunicorn_logger import GunicornLogger, scrub_path
from heltour.settings import environment
from heltour.tournament import lichessapi, tasks
from heltour.tournament.tests.testutils import Shush


class RedactTestCase(SimpleTestCase):
    def redacted(self, **fields):
        return logs.redact(None, "info", {"event": "something happened", **fields})

    def test_masks_email_addresses(self):
        self.assertEqual(
            logs.redact_text("Could not invite sgis@glbert.com to zulip"),
            "Could not invite [email] to zulip",
        )

    def test_masks_lichess_tokens(self):
        self.assertEqual(
            logs.redact_text(
                "players=liu_dKvawsUqOEyGU2EDno1x:lio_XFy7kli0rzdTfn1WtVkG,"
                "lip_CSh4NzWorZZKQZKkiTuc"
            ),
            "players=[token]:[token],[token]",
        )

    def test_masks_bearer_and_slack_tokens(self):
        self.assertEqual(
            logs.redact_text("Authorization: Bearer abc.DEF-123 and xoxb-12-ab"),
            "Authorization: Bearer [token] and [token]",
        )

    def test_masks_secrets_in_urls(self):
        self.assertEqual(
            logs.redact_text(
                "GET /auth/lichess/?code=abc123&state=xyz&league=team4545 "
                "postgresql://heltour:hunter2@db:5432/heltour "
                "https://hooks.slack.com/services/T0/B1/c2d3 "
                "/team4545/login/s3cr3t/"
            ),
            "GET /auth/lichess/?code=[redacted]&state=[redacted]&league=team4545 "
            "postgresql://[redacted]@db:5432/heltour "
            "https://hooks.slack.com/services/[redacted] "
            "/team4545/login/[redacted]/",
        )

    def test_masks_values_under_sensitive_keys(self):
        self.assertEqual(
            self.redacted(
                email="sgis@glbert.com",
                access_token="abc",
                Authorization="abc",
                password="abc",
                client_secret="abc",
                code="abc",
                zulip_error_code="BAD_REQUEST",
                lichess_user="glbert",
            ),
            {
                "event": "something happened",
                "email": "[redacted]",
                "access_token": "[redacted]",
                "Authorization": "[redacted]",
                "password": "[redacted]",
                "client_secret": "[redacted]",
                "code": "[redacted]",
                "zulip_error_code": "BAD_REQUEST",
                "lichess_user": "glbert",
            },
        )

    def test_masks_nested_values(self):
        self.assertEqual(
            self.redacted(
                response={"user": {"email": "a@b.org", "names": ["c@d.org", 7]}},
                error=ValueError("no such user e@f.org"),
            ),
            {
                "event": "something happened",
                "response": {"user": {"email": "[redacted]", "names": ["[email]", 7]}},
                "error": "no such user [email]",
            },
        )

    def test_masks_the_event_and_exception_text(self):
        self.assertEqual(
            logs.redact(
                None,
                "error",
                {
                    "event": "invited a@b.org",
                    "exception": "ZulipError: lip_abc123 for a@b.org",
                },
            ),
            {
                "event": "invited [email]",
                "exception": "ZulipError: [token] for [email]",
            },
        )


class FormatTestCase(SimpleTestCase):
    def emitted(self, log_format, emit):
        config = logs.logging_config(log_format, "INFO")["formatters"]["structured"]
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                foreign_pre_chain=config["foreign_pre_chain"],
                processors=config["processors"],
            )
        )
        for name in (
            "heltour.test_logs",
            "celery.app.trace",
            "django.server",
            "gunicorn.access",
        ):
            logger = logging.getLogger(name)
            self.addCleanup(logger.removeHandler, handler)
            self.addCleanup(setattr, logger, "propagate", logger.propagate)
            self.addCleanup(logger.setLevel, logger.level)
            logger.addHandler(handler)
            logger.propagate = False
            logger.setLevel(logging.INFO)
        emit()
        return stream.getvalue()

    def emit_structured(self):
        structlog.get_logger("heltour.test_logs").info(
            "game watch failed", game_id="abcd1234", games=2, note="a b"
        )

    def emit_exception(self):
        try:
            raise ValueError("no such user sgis@glbert.com")
        except ValueError:
            structlog.get_logger("heltour.test_logs").exception(
                "lookup failed", lichess_user="glbert"
            )

    def emit_foreign(self):
        logging.getLogger("heltour.test_logs").warning(
            "invited %s with %s", "sgis@glbert.com", "lip_abc123"
        )

    def emit_celery_success(self):
        task = {
            "id": "7",
            "name": "heltour.tournament.tasks.notify_slack_link",
            "runtime": 0.5,
            "return_value": "sgis@glbert.com",
            "args": "('sgis@glbert.com',)",
        }
        logging.getLogger("celery.app.trace").info(
            "Task %(name)s[%(id)s] succeeded in %(runtime)ss: %(return_value)s",
            task,
            extra={"data": task},
        )

    def emit_dev_server_request(self):
        logging.getLogger("django.server").info(
            '"%s" %s %s', "GET /auth/lichess/?code=abc&state=def HTTP/1.1", "200", "12"
        )

    def test_json_carries_the_event_and_fields(self):
        line = json.loads(self.emitted("json", self.emit_structured))
        self.assertRegex(line.pop("timestamp"), r"^\d{4}-\d\d-\d\dT[\d:.]+Z$")
        self.assertEqual(
            line,
            {
                "event": "game watch failed",
                "level": "info",
                "logger": "heltour.test_logs",
                "game_id": "abcd1234",
                "games": 2,
                "note": "a b",
            },
        )

    def test_text_appends_the_fields_to_one_line(self):
        self.assertRegex(
            self.emitted("text", self.emit_structured),
            r"^\S+Z \[INFO\] heltour\.test_logs: game watch failed "
            r'game_id=abcd1234 games=2 note="a b"\n$',
        )

    def test_both_formats_mask_exception_text(self):
        line = json.loads(self.emitted("json", self.emit_exception))
        self.assertEqual(line["event"], "lookup failed")
        self.assertIn("ValueError: no such user [email]", line["exception"])
        text = self.emitted("text", self.emit_exception)
        self.assertIn("ValueError: no such user [email]", text)
        self.assertNotIn("sgis@glbert.com", text)

    def test_both_formats_mask_records_from_other_libraries(self):
        line = json.loads(self.emitted("json", self.emit_foreign))
        self.assertEqual(line["event"], "invited [email] with [token]")
        self.assertIn(
            "[WARNING] heltour.test_logs: invited [email] with [token]",
            self.emitted("text", self.emit_foreign),
        )

    def test_celery_task_results_and_arguments_are_left_out(self):
        line = json.loads(self.emitted("json", self.emit_celery_success))
        del line["timestamp"]
        self.assertEqual(
            line,
            {
                "event": "task succeeded",
                "level": "info",
                "logger": "celery.app.trace",
                "task_id": "7",
                "task_name": "heltour.tournament.tasks.notify_slack_link",
                "runtime_seconds": 0.5,
            },
        )

    def test_dev_server_requests_lose_their_query_string(self):
        line = json.loads(self.emitted("json", self.emit_dev_server_request))
        self.assertEqual(line["event"], '"GET /auth/lichess/ HTTP/1.1" 200 12')

    def test_gunicorn_access_log_has_no_query_string(self):
        with patch.object(GunicornLogger, "__init__", return_value=None):
            gunicorn_logger = GunicornLogger()

        def emit():
            gunicorn_logger.access(
                Mock(status="302 Found", sent=0),
                Mock(),
                {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/auth/lichess/",
                    "QUERY_STRING": "code=abc&state=def",
                    "RAW_URI": "/auth/lichess/?code=abc&state=def",
                },
                timedelta(milliseconds=12),
            )

        line = json.loads(self.emitted("json", emit))
        del line["timestamp"]
        self.assertEqual(
            line,
            {
                "event": "request handled",
                "level": "info",
                "logger": "gunicorn.access",
                "http_method": "GET",
                "path": "/auth/lichess/",
                "http_status": 302,
                "response_bytes": 0,
                "duration_ms": 12,
            },
        )


class EnvironmentTestCase(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(Shush())

    def test_text_is_the_default_format(self):
        without_format = {
            key: value
            for key, value in os.environ.items()
            if key != "HELTOUR_LOG_FORMAT"
        }
        self.addCleanup(importlib.reload, environment)
        with patch.dict(os.environ, without_format, clear=True):
            importlib.reload(environment)
            self.assertEqual(environment.HELTOUR_LOG_FORMAT, "text")

    def test_json_is_opt_in(self):
        self.addCleanup(importlib.reload, environment)
        with patch.dict(os.environ, {"HELTOUR_LOG_FORMAT": "json"}):
            importlib.reload(environment)
            self.assertEqual(environment.HELTOUR_LOG_FORMAT, "json")


class ConfigurationTestCase(SimpleTestCase):
    def test_an_unknown_format_is_refused(self):
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "HELTOUR_LOG_FORMAT must be one of text, json, but it is 'yaml'",
        ):
            logs.logging_config("yaml", "INFO")

    def test_login_tokens_are_masked_in_request_paths(self):
        self.assertEqual(
            scrub_path("/team4545/login/s3cr3t-t0ken/"),
            "/team4545/login/[redacted]/",
        )
        self.assertEqual(scrub_path("/team4545/season/1/"), "/team4545/season/1/")
        self.assertEqual(scrub_path("/no/such/page/"), "/no/such/page/")


class BulkPairingLogTestCase(SimpleTestCase):
    def logged(self, records):
        return " ".join(
            f"{record.getMessage()} {record.__dict__} {record.exc_info}"
            for record in records
        )

    def start(self, tokens):
        tasks._start_league_games(
            tokens=tokens,
            clock=2700,
            increment=45,
            do_clockstart=True,
            clockstart=0,
            clockstart_in=6,
            variant="standard",
            rated=True,
            leaguename="Team League",
            league_games=[],
        )

    @patch("heltour.tournament.tasks.LeagueChannel")
    @patch("heltour.tournament.lichessapi.bulk_start_games")
    def test_rejected_tokens_are_not_logged(self, bulk_start_games, league_channel):
        bulk_start_games.side_effect = lichessapi.ApiClientError(
            'API failure: CLIENT-ERROR: [400] {"tokens": ["lio_rejectedTOKEN1"]}'
        )
        with self.assertLogs("heltour.tournament.models", level="INFO") as captured:
            self.start("lio_rejectedTOKEN1:lio_goodTOKEN2")
        self.assertNotIn("lio_", self.logged(captured.records))
        self.assertEqual(
            [record.getMessage() for record in captured.records],
            [
                "Received error from lichess api.",
                "Attempting to recover by removing rejected tokens.",
            ],
        )

    @patch("heltour.tournament.tasks.LeagueChannel")
    @patch("heltour.tournament.lichessapi.bulk_start_games")
    def test_a_failed_retry_does_not_log_tokens(self, bulk_start_games, league_channel):
        bulk_start_games.side_effect = [
            lichessapi.ApiClientError(
                'API failure: CLIENT-ERROR: [400] {"tokens": ["lio_rejectedTOKEN1"]}'
            ),
            lichessapi.ApiClientError(
                'API failure: CLIENT-ERROR: [400] {"tokens": ["lio_goodTOKEN3"]}'
            ),
        ]
        with self.assertLogs("heltour.tournament.models", level="INFO") as captured:
            self.start(
                "lio_rejectedTOKEN1:lio_goodTOKEN2,lio_goodTOKEN3:lio_goodTOKEN4"
            )
        self.assertNotIn("lio_", self.logged(captured.records))
        self.assertEqual(
            [record.getMessage() for record in captured.records],
            [
                "Received error from lichess api.",
                "Attempting to recover by removing rejected tokens.",
                "[ERROR] Failed to bulk start games for league Team League "
                "after removing rejected tokens.",
            ],
        )


class PrivateError(Exception):
    log_message = False


class ContextTestCase(SimpleTestCase):
    def fields(self, **subjects):
        with self.assertLogs("heltour.test_logs", level="INFO") as captured:
            structlog.get_logger("heltour.test_logs").about(**subjects).info("event")
        standard = {*logging.makeLogRecord({}).__dict__, "message", "asctime"}
        record = captured.records[0].__dict__
        return {key: record[key] for key in record.keys() - standard}

    def test_a_league_is_its_tag(self):
        self.assertEqual(
            self.fields(league=SimpleNamespace(tag="team4545")), {"league": "team4545"}
        )

    def test_a_round_is_its_id_and_its_season_id(self):
        self.assertEqual(
            self.fields(round_=SimpleNamespace(pk=7, season_id=3)),
            {"season_id": 3, "round_id": 7},
        )

    def test_a_pairing_is_its_id(self):
        self.assertEqual(
            self.fields(pairing=SimpleNamespace(pk=11)), {"pairing_id": 11}
        )

    def test_a_player_is_an_id_and_a_lichess_username_without_the_email(self):
        player = SimpleNamespace(
            pk=5, lichess_username="glbert", email="sgis@glbert.com"
        )
        self.assertEqual(
            self.fields(player=player), {"player_id": 5, "lichess_user": "glbert"}
        )

    def test_a_registration_is_an_id_and_a_lichess_username_without_the_email(self):
        registration = SimpleNamespace(
            pk=9, lichess_username="glbert", email="sgis@glbert.com"
        )
        self.assertEqual(
            self.fields(registration=registration),
            {"registration_id": 9, "lichess_user": "glbert"},
        )

    def test_a_response_is_its_status_and_size_without_the_body(self):
        response = SimpleNamespace(status_code=400, text="sgis@glbert.com")
        self.assertEqual(
            self.fields(response=response), {"http_status": 400, "response_bytes": 15}
        )

    def test_several_subjects_combine(self):
        self.assertEqual(
            self.fields(
                league=SimpleNamespace(tag="team4545"), pairing=SimpleNamespace(pk=11)
            ),
            {"league": "team4545", "pairing_id": 11},
        )

    def test_an_unknown_subject_is_refused(self):
        with self.assertRaises(KeyError):
            structlog.get_logger("heltour.test_logs").about(email="sgis@glbert.com")


class ErrorTestCase(SimpleTestCase):
    def described(self, **fields):
        return logs.describe_errors(None, "error", fields)

    def test_an_error_becomes_its_type_and_message(self):
        self.assertEqual(
            self.described(error=KeyError("games")),
            {"error": "'games'", "error_type": "KeyError"},
        )

    def test_an_error_without_a_message_is_only_its_type(self):
        self.assertEqual(
            self.described(error=ValueError()), {"error_type": "ValueError"}
        )

    def test_a_text_error_is_left_alone(self):
        self.assertEqual(self.described(error="Not allowed"), {"error": "Not allowed"})

    def test_a_mail_error_loses_its_message(self):
        error = SMTPRecipientsRefused({"sgis@glbert.com": (550, b"no")})
        self.assertEqual(
            self.described(error=error), {"error_type": "SMTPRecipientsRefused"}
        )

    def test_an_error_marked_private_loses_its_message(self):
        self.assertEqual(
            self.described(error=PrivateError("lio_abc")),
            {"error_type": "PrivateError"},
        )

    def test_an_error_caused_by_a_private_error_loses_its_message(self):
        error = ValueError("wrapped")
        error.__cause__ = PrivateError("lio_abc")
        self.assertEqual(self.described(error=error), {"error_type": "ValueError"})

    def test_a_private_error_loses_its_traceback(self):
        with self.assertLogs("heltour.test_logs", level="ERROR") as captured:
            try:
                raise PrivateError("lio_abc")
            except PrivateError:
                structlog.get_logger("heltour.test_logs").exception("lookup failed")
        record = captured.records[0]
        self.assertFalse(record.exc_info)
        self.assertEqual(record.error_type, "PrivateError")
        self.assertNotIn("lio_abc", captured.output[0])

    def test_another_error_keeps_its_traceback(self):
        try:
            raise ValueError("no such game")
        except ValueError:
            self.assertEqual(self.described(exc_info=True), {"exc_info": True})
