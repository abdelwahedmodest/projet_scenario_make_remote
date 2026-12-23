import importlib
import json
import os
import unittest
from unittest.mock import call, patch

import requests


gemini = importlib.import_module("modules.02_generate_article_gemini")


VALID_ARTICLE = {
    "title": "A thoughtful weekend in Lisbon",
    "html": "<p>Article</p>",
    "description": "Explore Lisbon on foot with practical ideas for a relaxed weekend.",
    "labels": ["Lisbon travel", "weekend walks", "local sights"],
}


def _response(status_code, payload):
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(payload).encode("utf-8")
    response.headers["Content-Type"] = "application/json"
    return response


@patch.dict(os.environ, {"BLOG_PROFILE": "travel"})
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
                {"candidates": [{"content": {"parts": [{"text": json.dumps(VALID_ARTICLE)}]}}]},
            ),
        ]

        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            article = gemini.generate_article(self.row)

        self.assertEqual(article["html"], VALID_ARTICLE["html"])
        self.assertIn("/models/gemini-3.5-flash-lite:", post.call_args_list[0].args[0])
        self.assertIn("/models/gemini-3.8-flash:", post.call_args_list[1].args[0])

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests, "post")
    def test_quota_403_uses_next_model(self, post, _setting):
        post.side_effect = [
            _response(403, {"error": {"message": "RESOURCE_EXHAUSTED: quota exceeded"}}),
            _response(
                200,
                {"candidates": [{"content": {"parts": [{"text": json.dumps(VALID_ARTICLE)}]}}]},
            ),
        ]

        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            gemini.generate_article(self.row)

        self.assertEqual(post.call_count, 2)
        self.assertIn("/models/gemini-3.8-flash:", post.call_args_list[1].args[0])

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests, "post")
    def test_timeout_switches_model_and_uses_shorter_timeout(self, post, _setting):
        post.side_effect = [
            requests.exceptions.ReadTimeout("read timed out"),
            _response(
                200,
                {"candidates": [{"content": {"parts": [{"text": json.dumps(VALID_ARTICLE)}]}}]},
            ),
        ]

        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            article = gemini.generate_article(self.row)

        self.assertEqual(article["html"], VALID_ARTICLE["html"])
        self.assertEqual(post.call_args_list[0].kwargs["timeout"], (10, 60))
        self.assertIn("/models/gemini-3.8-flash:", post.call_args_list[1].args[0])

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests, "post")
    def test_invalid_json_retries_once(self, post, _setting):
        def success(text):
            return _response(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})

        post.side_effect = [success("invalid JSON"), success(json.dumps(VALID_ARTICLE))]
        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            article = gemini.generate_article(self.row)
        self.assertEqual(article["html"], VALID_ARTICLE["html"])
        self.assertEqual(post.call_count, 2)

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini, "is_automaintenance", return_value=True)
    @patch.object(gemini.requests, "post")
    def test_english_label_is_reported_in_correction(self, post, _auto, _setting):
        valid = {
            "title": "Conseils pour entretenir sa voiture au quotidien",
            "html": "<h2>Entretien courant</h2><p>Vérifiez régulièrement les niveaux de votre voiture.</p>",
            "description": "Découvrez les vérifications courantes pour entretenir votre voiture au quotidien.",
            "labels": ["entretien automobile", "système ABS", "capteurs de vitesse de roue"],
        }
        invalid = {**valid, "labels": ["entretien automobile", "système ABS", "wheel speed sensors"]}

        def success(article):
            return _response(200, {"candidates": [{"content": {"parts": [{"text": json.dumps(article)}]}}]})

        post.side_effect = [success(invalid), success(valid)]
        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            result = gemini.generate_article(self.row)
        self.assertEqual(result["labels"], valid["labels"])
        correction = post.call_args_list[1].kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("wheel speed sensors", correction)
        self.assertEqual(post.call_count, 2)

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.time, "sleep")
    @patch.object(gemini.requests, "post")
    def test_full_model_pass_retries_after_all_models_return_503(
        self, post, sleep, _setting
    ):
        model_count = len(
            [gemini.MODEL_NAME]
            + [model for model in gemini.FALLBACK_MODELS if model != gemini.MODEL_NAME]
        )
        unavailable_responses = [
            _response(503, {"error": {"message": "Service unavailable"}})
            for _ in range(model_count)
        ]
        post.side_effect = [
            *unavailable_responses,
            _response(
                200,
                {"candidates": [{"content": {"parts": [{"text": json.dumps(VALID_ARTICLE)}]}}]},
            ),
        ]

        with self.assertLogs(gemini.LOGGER, level="WARNING"):
            article = gemini.generate_article(self.row)

        self.assertEqual(article["html"], VALID_ARTICLE["html"])
        self.assertEqual(post.call_count, model_count + 1)
        self.assertEqual(sleep.call_args_list, [call(5)])
        self.assertIn("/models/gemini-3.5-flash-lite:", post.call_args_list[-1].args[0])


if __name__ == "__main__":
    unittest.main()
