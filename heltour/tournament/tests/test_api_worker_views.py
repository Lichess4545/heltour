from platform import python_version
from unittest.mock import Mock, patch

from django import __version__ as djangoversion
from django.conf import settings
from django.test import SimpleTestCase

from heltour.api_worker.views import _do_lichess_api_call
from heltour.tournament.tests.testutils import Shush


class LichessApiCallTestCase(SimpleTestCase):
    @patch("requests.post", return_value=Mock(status_code=200, text="mocktext"))
    @patch("django.core.cache.cache.set")
    def test_do_lichess_api_call(self, cs, rp):
        fake_params = {"param1": "yes", "param2": "no"}
        post = (
            "players=liu_dKvawsUqOEyGU2EDno1x:lio_XFy7kli0rzdTfn1WtVkG,"
            "lip_CSh4NzWorZZKQZKkiTuc:lio_XFy7kli0rzdTfn1WtVkG"
        )
        headers = {
            "User-Agent": (
                f"Lichess4545 (heltour/{settings.HELTOUR_VERSION}; "
                f"django/{djangoversion}; python/{python_version()})"
            )
        }
        with self.assertLogs(level="INFO") as logs:
            _do_lichess_api_call(
                redis_key="fake_redis_key",
                path="fake_path",
                method="POST",
                post_data=post,
                params=fake_params,
                priority=1,
                max_retries=1,
                format=None,
            )
        logger_pre = "INFO:heltour.api_worker.views:"
        self.assertEqual(
            logs.output,
            [
                f"{logger_pre}API call",
                f"{logger_pre}API success",
            ],
        )
        self.assertEqual(
            [
                {
                    key: value
                    for key, value in record.__dict__.items()
                    if key in ("http_method", "lichess_path", "post_data", "params")
                }
                for record in logs.records
            ],
            [
                {"http_method": "POST", "lichess_path": "fake_path"},
                {"http_method": "POST", "lichess_path": "fake_path"},
            ],
        )
        rp.assert_called_once_with(
            f"{settings.LICHESS_DOMAIN}fake_path",
            params=fake_params,
            data=post,
            headers=headers,
        )
        cs.assert_called_once_with("fake_redis_key", "mocktext", timeout=60)

