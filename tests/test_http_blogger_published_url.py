import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from modules import http_blogger_published_url as blogger


def _response(status_code, payload):
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(payload).encode("utf-8")
    return response


class HttpBloggerPublishedUrlTests(unittest.TestCase):
    def setUp(self):
        self.settings = patch.object(
            blogger,
            "_get_settings",
            return_value=("test-blog", 10, 2),
        )
        self.settings.start()
        self.addCleanup(self.settings.stop)

    @patch("modules.common.google_credentials")
    @patch.object(blogger.requests, "get")
    def test_reads_published_url_with_shared_google_credentials(self, mock_get, credentials):
        credentials.return_value = SimpleNamespace(token="shared-access-token")
        mock_get.return_value = _response(
            200,
            {"id": "post-123", "url": "https://example.blogspot.com/post", "status": "LIVE"},
        )

        result = blogger.get_published_url("post-123")

        self.assertEqual(result["publishedURL"], "https://example.blogspot.com/post")
        self.assertEqual(result["status"], "LIVE")
        self.assertEqual(
            mock_get.call_args.kwargs["headers"]["Authorization"],
            "Bearer shared-access-token",
        )
        credentials.assert_called_once_with(allow_service_account=False)

    @patch("modules.common.google_credentials")
    @patch.object(blogger.requests, "get")
    def test_401_forces_one_refresh_using_the_shared_token_file(self, mock_get, credentials):
        credentials.side_effect = [
            SimpleNamespace(token="expired-token"),
            SimpleNamespace(token="renewed-token"),
        ]
        mock_get.side_effect = [
            _response(401, {"error": {"message": "Invalid Credentials"}}),
            _response(
                200,
                {"id": "post-123", "url": "https://example.blogspot.com/post", "status": "LIVE"},
            ),
        ]

        result = blogger.get_published_url("post-123")

        self.assertEqual(result["publishedURL"], "https://example.blogspot.com/post")
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(
            mock_get.call_args.kwargs["headers"]["Authorization"],
            "Bearer renewed-token",
        )
        self.assertEqual(
            credentials.call_args_list[1].kwargs,
            {"allow_service_account": False, "force_refresh": True},
        )

    @patch("modules.common.google_credentials")
    @patch.object(blogger.requests, "get")
    def test_http_error_includes_google_response_detail(self, mock_get, credentials):
        credentials.return_value = SimpleNamespace(token="access-token")
        mock_get.return_value = _response(
            400,
            {"error": {"message": "Requested entity was not found", "status": "INVALID_ARGUMENT"}},
        )

        with self.assertRaisesRegex(RuntimeError, "HTTP 400.*Requested entity was not found"):
            blogger.get_published_url("post-123")

    @patch("modules.common.google_credentials")
    @patch.object(blogger.requests, "get")
    def test_404_stays_pending_and_includes_google_error_detail(self, mock_get, credentials):
        credentials.return_value = SimpleNamespace(token="access-token")
        mock_get.return_value = _response(
            404,
            {"error": {"message": "Post not found", "status": "NOT_FOUND"}},
        )

        result = blogger.get_published_url("post-123")

        self.assertEqual(result["lookup_status"], "PENDING")
        self.assertIn("Post not found", result["error"])

    @patch("modules.common.google_credentials")
    def test_draft_skips_the_http_request_and_oauth(self, credentials):
        result = blogger.get_published_url("post-123", post_status="DRAFT")

        self.assertEqual(result["lookup_status"], "SKIPPED")
        credentials.assert_not_called()

    def test_mock_needs_no_profile_or_credentials(self):
        result = blogger.get_published_url("post-123", mock=True)

        self.assertEqual(result["lookup_status"], "MOCK")
        self.assertEqual(result["status"], "LIVE")


if __name__ == "__main__":
    unittest.main()
