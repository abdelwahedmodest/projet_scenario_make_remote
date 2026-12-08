import importlib
import json
import unittest
from unittest.mock import patch

import requests


gemini = importlib.import_module("modules.02_generate_article_gemini")


def _response(status_code, payload):
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(payload).encode("utf-8")
    response.headers["Content-Type"] = "application/json"
    return response


class GeminiFallbackTests(unittest.TestCase):
    def setUp(self):
        self.row = {
            "A": "Europe",
            "B": "Lisbon",
            "C": "Slow travel",
            "D": "A Weekend in Lisbon",
            "E": "A relaxed weekend itinerary",
        }

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests, "post")
    def test_503_switches_to_first_fallback_model(self, post, _setting):
        post.side_effect = [
            _response(503, {"error": {"message": "Service unavailable"}}),
            _response(
                200,
                {"candidates": [{"content": {"parts": [{"text": "<p>Article</p>"}]}}]},
            ),
        ]

        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            article = gemini.generate_article(self.row)

        self.assertEqual(article, "<p>Article</p>")
        self.assertIn("/models/gemini-3.5-flash-lite:", post.call_args_list[0].args[0])
        self.assertIn("/models/gemini-4-hydrogen:", post.call_args_list[1].args[0])

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests, "post")
    def test_quota_403_uses_next_model(self, post, _setting):
        post.side_effect = [
            _response(403, {"error": {"message": "RESOURCE_EXHAUSTED: quota exceeded"}}),
            _response(
                200,
                {"candidates": [{"content": {"parts": [{"text": "<p>Article</p>"}]}}]},
            ),
        ]

        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            gemini.generate_article(self.row)

        self.assertEqual(post.call_count, 2)
        self.assertIn("/models/gemini-4-hydrogen:", post.call_args_list[1].args[0])


if __name__ == "__main__":
    unittest.main()
