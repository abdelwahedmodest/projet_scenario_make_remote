import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import requests
from dotenv import dotenv_values

from modules import http_blogger_published_url as blogger


BASE_CONFIG = """\
HTTP_BLOGGER_CLIENT_ID=test-client
HTTP_BLOGGER_CLIENT_SECRET=test-secret
HTTP_BLOGGER_AUTH_URI=https://accounts.google.com/o/oauth2/v2/auth
HTTP_BLOGGER_TOKEN_URI=https://oauth2.googleapis.com/token
HTTP_BLOGGER_SCOPE=https://www.googleapis.com/auth/blogger
HTTP_BLOGGER_REDIRECT_URI=https://example.com/oauth/callback
HTTP_BLOGGER_ALLOWED_ORIGIN=https://www.googleapis.com
HTTP_BLOGGER_BLOG_ID=test-blog
HTTP_BLOGGER_TIMEOUT=10
"""


def _response(status_code, payload):
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(payload).encode("utf-8")
    return response


class HttpBloggerPublishedUrlTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.env_path = Path(self.temp_dir.name) / ".env.http_blogger"

    def write_env(self, extra=""):
        self.env_path.write_text(BASE_CONFIG + extra, encoding="utf-8")

    def test_authorization_url_includes_offline_consent_parameters(self):
        self.write_env()

        params = parse_qs(urlparse(blogger.build_authorization_url(self.env_path)).query)

        self.assertEqual(params["client_id"], ["test-client"])
        self.assertEqual(params["redirect_uri"], ["https://example.com/oauth/callback"])
        self.assertEqual(params["scope"], ["https://www.googleapis.com/auth/blogger"])
        self.assertEqual(params["access_type"], ["offline"])
        self.assertEqual(params["prompt"], ["consent"])

    @patch.object(blogger.requests, "get")
    @patch.object(blogger.requests, "post")
    def test_authorization_code_is_exchanged_and_used_for_get(self, mock_post, mock_get):
        self.write_env("HTTP_BLOGGER_AUTH_CODE=one-time-code\n")
        mock_post.return_value = _response(
            200,
            {"access_token": "new-access-token", "refresh_token": "new-refresh-token"},
        )
        mock_get.return_value = _response(
            200,
            {"id": "post-123", "url": "https://example.blogspot.com/post", "status": "LIVE"},
        )

        result = blogger.get_published_url("post-123", env_path=self.env_path)

        self.assertEqual(result["publishedURL"], "https://example.blogspot.com/post")
        self.assertEqual(result["status"], "LIVE")
        self.assertEqual(
            mock_get.call_args.kwargs["headers"]["Authorization"],
            "Bearer new-access-token",
        )
        saved = dotenv_values(self.env_path, interpolate=False)
        self.assertEqual(saved["HTTP_BLOGGER_REFRESH_TOKEN"], "new-refresh-token")
        self.assertEqual(saved["HTTP_BLOGGER_AUTH_CODE"], "")

    @patch.object(blogger.requests, "get")
    @patch.object(blogger.requests, "post")
    def test_401_refreshes_access_token_and_retries_get(self, mock_post, mock_get):
        self.write_env(
            "HTTP_BLOGGER_ACCESS_TOKEN=expired-token\n"
            "HTTP_BLOGGER_REFRESH_TOKEN=valid-refresh-token\n"
        )
        mock_post.return_value = _response(200, {"access_token": "renewed-token"})
        mock_get.side_effect = [
            _response(401, {"error": "invalid_token"}),
            _response(
                200,
                {"id": "post-123", "url": "https://example.blogspot.com/post", "status": "LIVE"},
            ),
        ]

        result = blogger.get_published_url("post-123", env_path=self.env_path)

        self.assertEqual(result["publishedURL"], "https://example.blogspot.com/post")
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(
            mock_get.call_args.kwargs["headers"]["Authorization"],
            "Bearer renewed-token",
        )

    def test_missing_tokens_explains_oauth_setup_and_mock_needs_no_env(self):
        self.write_env()

        with self.assertRaisesRegex(ValueError, "HTTP_BLOGGER_REFRESH_TOKEN"):
            blogger.get_published_url("post-123", env_path=self.env_path)

        mock_result = blogger.get_published_url("post-123", mock=True)
        self.assertEqual(mock_result["lookup_status"], "MOCK")
        self.assertEqual(mock_result["status"], "LIVE")

    def test_profile_overrides_shared_http_blog_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile_path = root / ".env.automaintenance"
            profile_path.write_text(
                "HTTP_BLOGGER_BLOG_ID=maintenance-blog\n"
                "HTTP_BLOGGER_CLIENT_ID=VOTRE_CLIENT_ID_OAUTH\n",
                encoding="utf-8",
            )
            shared_path = root / "modules" / ".env.http_blogger"
            shared_path.parent.mkdir()
            shared_path.write_text(
                "HTTP_BLOGGER_CLIENT_ID=shared-client\n",
                encoding="utf-8",
            )
            with patch.object(blogger, "PROJECT_ROOT", root), patch.object(
                blogger, "DEFAULT_ENV_PATH", shared_path
            ), patch.dict("os.environ", {"BLOG_PROFILE": "automaintenance"}):
                config = blogger._read_config(None)

        self.assertEqual(config["HTTP_BLOGGER_BLOG_ID"], "maintenance-blog")
        self.assertEqual(config["HTTP_BLOGGER_CLIENT_ID"], "shared-client")


if __name__ == "__main__":
    unittest.main()
