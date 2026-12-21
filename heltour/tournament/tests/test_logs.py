import io
import logging
from datetime import timedelta
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from heltour import logs
from heltour.gunicorn_logger import GunicornLogger, scrub_path
from heltour.tournament import lichessapi, tasks


class RedactTestCase(SimpleTestCase):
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


class FormatTestCase(SimpleTestCase):
    def emitted(self, emit):
        config = logs.logging_config("INFO")
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(
            logs.RedactingFormatter(config["formatters"]["standard"]["format"])
        )
        handler.addFilter(logs.TrimForeignRecords())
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

    def emit_exception(self):
        try:
            raise ValueError("no such user sgis@glbert.com")
        except ValueError:
            logging.getLogger("heltour.test_logs").exception("lookup failed")

    def emit_foreign(self):
        logging.getLogger("heltour.test_logs").warning(
            "invited %s with %s", "sgis@glbert.com", "lip_abc123"
        )

    def emit_celery_success(self):
        task = {
            "id": "7",
            "name": "heltour.tournament.tasks.notify_slack_link",
            "runtime": 0.5,
            "return_value": "glbert",
            "args": "('glbert',)",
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

    def test_masks_exception_text(self):
        text = self.emitted(self.emit_exception)
        self.assertIn("[ERROR] heltour.test_logs: lookup failed", text)
        self.assertIn("ValueError: no such user [email]", text)
        self.assertNotIn("sgis@glbert.com", text)

    def test_masks_records_from_other_libraries(self):
        self.assertIn(
            "[WARNING] heltour.test_logs: invited [email] with [token]",
            self.emitted(self.emit_foreign),
        )

    def test_celery_task_results_are_left_out(self):
        self.assertTrue(
            self.emitted(self.emit_celery_success).endswith(
                "[INFO] celery.app.trace: Task "
                "heltour.tournament.tasks.notify_slack_link[7] succeeded in 0.5s\n"
            )
        )

    def test_dev_server_requests_lose_their_query_string(self):
        self.assertTrue(
            self.emitted(self.emit_dev_server_request).endswith(
                '[INFO] django.server: "GET /auth/lichess/ HTTP/1.1" 200 12\n'
            )
        )

    def test_gunicorn_access_log_has_no_query_string(self):
        with patch.object(GunicornLogger, "__init__", return_value=None):
            gunicorn_logger = GunicornLogger()
        gunicorn_logger.access_log = logging.getLogger("gunicorn.access")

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

        self.assertTrue(
            self.emitted(emit).endswith(
                "[INFO] gunicorn.access: GET /auth/lichess/ 302 0 12ms\n"
            )
        )


class ConfigurationTestCase(SimpleTestCase):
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
