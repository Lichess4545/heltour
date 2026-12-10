from platform import python_version
from unittest.mock import Mock, patch

from django import __version__ as djangoversion
from django.conf import settings
from django.test import SimpleTestCase

from heltour.api_worker.views import (
    _clean,
    _do_lichess_api_call,
    _post_data_cleaned,
    _trunc,
)
from heltour.tournament.tests.testutils import Shush


class HelpersTestCase(SimpleTestCase):
    # the "secrets" below are no actual secrets, just of the same form.
    def test_clean(self):
        self.assertEqual(_clean("lip_CSh4NzWorZZKQZKkiTuc"), "lip_***")
        self.assertEqual(_clean("liu_dKvawsUqOEyGU2EDno1x"), "liu_***")
        self.assertEqual(_clean("lio_XFy7kli0rzdTfn1WtVkG"), "lio_***")
        self.assertEqual(
            _clean(
                 "liu_dKvawsUqOEyGU2EDno1x:lio_XFy7kli0rzdTfn1WtVkG,"
                 "lip_CSh4NzWorZZKQZKkiTuc:lio_XFy7kli0rzdTfn1WtVkG"
            ),
            "liu_***:lio_***,lip_***:lio_***",
        )

    def test_truncation(self):
        self.assertEqual(
            _trunc("123456789012345678901234567890"),
            "123456789012345678901234567890"
        )
        self.assertEqual(
            _trunc("1234567890123456789012345678901"),
            "123456789012345678901234567..."
        )
        self.assertEqual(
            _trunc("12345678901234567890123", length=3),
            "..."
        )

    def test_post_data_string(self):
        self.assertEqual(
            _post_data_cleaned("my secret code is lip_CSh4NzWorZZKQZKkiTuc"),
            "my secret code is lip_***",
        )
        self.assertEqual(
            _post_data_cleaned({"text": "the secret code is liu_dKvawsUqOEyGU2EDno1x"}),
            {"text": "the secret code is liu_***"},
        )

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
                f"{logger_pre}API call: POST {settings.LICHESS_DOMAIN}fake_path",
                f"{logger_pre}POST data: players=liu_***:lio_***,lip...",
                f"{logger_pre}API success",
            ],
        )
        rp.assert_called_once_with(
            f"{settings.LICHESS_DOMAIN}fake_path",
            params=fake_params,
            data=post,
            headers=headers,
        )
        cs.assert_called_once_with("fake_redis_key", "mocktext", timeout=60)

