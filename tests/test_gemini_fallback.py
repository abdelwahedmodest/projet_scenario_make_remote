import importlib
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch, call

import requests

from modules.article_metadata import validate_article, visible_text

gemini = importlib.import_module("modules.02_generate_article_gemini")

FRENCH = {
    "title": "Conseils pour entretenir sa voiture au quotidien",
    "html": "<h2>Entretien courant</h2><p>Vérifiez régulièrement les niveaux de votre voiture et consultez le carnet du constructeur pour connaître les intervalles recommandés.</p>",
    "description": "Découvrez les vérifications courantes pour entretenir votre voiture et suivre les recommandations du constructeur.",
    "labels": ["entretien automobile", "conseils pratiques", "entretien du véhicule"],
}
ROW = {"A": "Europe", "B": "France", "C": "Entretien", "D": "Entretien automobile", "E": "Conseils pratiques"}


def response(status, article=None):
    result = requests.Response()
    result.status_code = status
    payload = {"error": {"message": "unavailable"}} if article is None else {
        "candidates": [{"content": {"parts": [{"text": json.dumps(article)}]}}]
    }
    result._content = json.dumps(payload).encode()
    return result


class FrenchValidationTests(unittest.TestCase):
    def test_visible_french_ignores_attributes_and_scripts(self):
        html = ('<div title="English attributes are not editorial content">'
                '<script>the quick brown fox jumps over the lazy dog</script>'
                '<style>body { color: red }</style><span hidden>hidden English text</span>'
                '<p>Vérifiez les niveaux &amp; entretenez votre voiture.</p></div>')
        self.assertEqual(visible_text(html), "Vérifiez les niveaux & entretenez votre voiture.")
        article = {**FRENCH, "html": html}
        self.assertEqual(validate_article(article, french=True)["html"], html)

    def test_short_labels_and_brands_are_tolerated(self):
        article = {**FRENCH, "labels": ["Toyota", "ABS", "entretien courant"]}
        self.assertEqual(validate_article(article, french=True)["labels"], article["labels"])

    def test_english_paragraph_rejected(self):
        article = {**FRENCH, "html": "<p>Always check the engine oil regularly and follow the instructions in your owner manual to keep your vehicle running smoothly for many years.</p>"}
        with self.assertRaisesRegex(ValueError, "français"):
            validate_article(article, french=True)


@patch.dict(os.environ, {
    "BLOG_PROFILE": "automaintenance", "GEMINI_MODEL": "test-primary",
    "GEMINI_FALLBACK_MODEL": "test-fallback", "GEMINI_MAX_RETRIES": "2",
    "GEMINI_FALLBACK_MAX_RETRIES": "2",
    "GEMINI_CONNECT_TIMEOUT": "5", "GEMINI_READ_TIMEOUT": "28",
})
class GeminiRetryTests(unittest.TestCase):
    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests.Session, "post")
    def test_english_label_is_reported_in_correction(self, post, _setting):
        invalid = {**FRENCH, "labels": ["entretien automobile", "système ABS", "wheel speed sensors"]}
        post.side_effect = [response(200, invalid), response(200, FRENCH)]
        result = gemini.generate_article(ROW)
        self.assertEqual(result["labels"], FRENCH["labels"])
        correction = post.call_args_list[1].kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("wheel speed sensors", correction)

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.time, "sleep")
    @patch.object(gemini.requests.Session, "post")
    def test_timeout_and_quota_are_retried(self, post, sleep, _setting):
        quota = response(403)
        quota._content = b'{"error": {"message": "RESOURCE_EXHAUSTED quota"}}'
        post.side_effect = [requests.exceptions.ReadTimeout(), quota, response(200, FRENCH)]
        self.assertEqual(gemini.generate_article(ROW)["title"], FRENCH["title"])
        self.assertEqual(sleep.call_count, 2)

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.random, "uniform", return_value=0.25)
    @patch.object(gemini.time, "sleep")
    @patch.object(gemini.requests.Session, "post")
    def test_503_then_success(self, post, sleep, _random, _setting):
        post.side_effect = [response(503), response(200, FRENCH)]
        self.assertEqual(gemini.generate_article(ROW)["title"], FRENCH["title"])
        sleep.assert_called_once_with(2.25)
        self.assertEqual(post.call_args_list[0].args[0], post.call_args_list[1].args[0])

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.random, "uniform", return_value=0)
    @patch.object(gemini.time, "sleep")
    @patch.object(gemini.requests.Session, "post")
    def test_fallback_after_backoff(self, post, sleep, _random, _setting):
        post.side_effect = [response(503) for _ in range(3)] + [response(200, FRENCH)]
        self.assertEqual(gemini.generate_article(ROW)["title"], FRENCH["title"])
        self.assertEqual(sleep.call_args_list, [call(2), call(4)])
        self.assertIn("/models/test-fallback:", post.call_args.args[0])

    def test_session_reused_and_timeouts_bounded_across_models(self):
        with patch.object(gemini.requests, "Session") as factory, \
             patch.object(gemini.time, "sleep") as sleep:
            session = factory.return_value.__enter__.return_value
            session.post.side_effect = [
                response(503), response(503), response(503),
                requests.exceptions.ConnectTimeout(), requests.exceptions.ReadTimeout(),
                requests.exceptions.ReadTimeout(),
            ]
            with self.assertRaises(requests.exceptions.ReadTimeout):
                gemini._request_gemini({}, "test-key", session)
            self.assertEqual(session.post.call_count, 6)
            self.assertEqual(sleep.call_count, 4)
            for invocation in session.post.call_args_list:
                self.assertEqual(invocation.kwargs["timeout"], (5.0, 28.0))
            self.assertIn("/models/test-primary:", session.post.call_args_list[0].args[0])
            self.assertIn("/models/test-fallback:", session.post.call_args_list[3].args[0])

    def test_fallback_defaults_to_one_attempt_after_primary_503s(self):
        with patch.dict(os.environ, {
            "GEMINI_MAX_RETRIES": "2", "GEMINI_FALLBACK_MAX_RETRIES": "",
        }), patch.object(gemini.time, "sleep") as sleep:
            session = unittest.mock.Mock()
            session.post.side_effect = [
                response(503), response(503), response(503),
                requests.exceptions.ReadTimeout(),
            ]
            with self.assertRaises(requests.exceptions.ReadTimeout):
                gemini._request_gemini({}, "test-key", session)
            self.assertEqual(session.post.call_count, 4)
            self.assertEqual(sleep.call_count, 2)
            self.assertIn("/models/test-fallback:", session.post.call_args.args[0])

    def test_legacy_attempts_and_retry_precedence(self):
        with patch.dict(os.environ, {"GEMINI_MAX_RETRIES": "", "GEMINI_MAX_ATTEMPTS": "4"}):
            self.assertEqual(gemini._primary_retries(), 3)
        with patch.dict(os.environ, {"GEMINI_MAX_RETRIES": "1", "GEMINI_MAX_ATTEMPTS": "4"}):
            self.assertEqual(gemini._primary_retries(), 1)

    def test_generation_and_correction_share_session(self):
        with patch.object(gemini, "setting", return_value="test-key"), \
             patch.object(gemini.requests, "Session") as factory:
            session = factory.return_value.__enter__.return_value
            session.post.side_effect = [response(200, {}), response(200, FRENCH)]
            self.assertEqual(gemini.generate_article(ROW)["title"], FRENCH["title"])
            factory.assert_called_once()
            self.assertEqual(session.post.call_count, 2)
            factory.return_value.__exit__.assert_called_once()

    def test_configurable_timeouts_and_attempts(self):
        with patch.dict(os.environ, {
            "GEMINI_CONNECT_TIMEOUT": "1.5", "GEMINI_READ_TIMEOUT": "12",
            "GEMINI_MAX_RETRIES": "0", "GEMINI_FALLBACK_MODEL": "",
        }), patch.object(gemini.requests, "Session") as factory:
            session = factory.return_value.__enter__.return_value
            session.post.return_value = response(503)
            with self.assertRaises(requests.HTTPError):
                gemini._request_gemini({}, "test-key", session)
            session.post.assert_called_once()
            self.assertEqual(session.post.call_args.kwargs["timeout"], (1.5, 12.0))

    def test_invalid_configuration_fails_before_request(self):
        for name, value in (("GEMINI_CONNECT_TIMEOUT", "0"),
                            ("GEMINI_READ_TIMEOUT", "nan"),
                            ("GEMINI_MAX_RETRIES", "5"),
                            ("GEMINI_FALLBACK_MAX_RETRIES", "-1")):
            with self.subTest(name=name), patch.dict(os.environ, {name: value}):
                session = unittest.mock.Mock()
                with self.assertRaisesRegex(ValueError, name):
                    gemini._request_gemini({}, "test-key", session)
                session.post.assert_not_called()

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.time, "sleep")
    @patch.object(gemini.requests.Session, "post")
    def test_correction_also_retries(self, post, sleep, _setting):
        invalid = {**FRENCH, "html": "<p>Always check the engine oil regularly and follow the instructions in your owner manual to keep your vehicle running smoothly for many years.</p>"}
        post.side_effect = [response(200, invalid), response(503), response(200, FRENCH)]
        self.assertEqual(gemini.generate_article(ROW)["title"], FRENCH["title"])
        self.assertEqual(post.call_count, 3)
        sleep.assert_called_once()
        correction = post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("tout le texte visible", correction)

    @patch.object(gemini, "setting", return_value="test-key")
    @patch.object(gemini.requests.Session, "post")
    def test_non_retryable_error_propagates(self, post, _setting):
        post.return_value = response(400)
        with self.assertRaises(requests.HTTPError):
            gemini.generate_article(ROW)
        self.assertEqual(post.call_count, 1)

    @patch.object(gemini.requests.Session, "post")
    def test_mock_never_calls_api(self, post):
        self.assertIn("html", gemini.generate_article(ROW, mock=True))
        post.assert_not_called()


class MockCliTests(unittest.TestCase):
    def test_profile_mock_without_env_file(self):
        env = os.environ.copy()
        env.pop("BLOG_MOCK", None)
        env.pop("BLOG_PROFILE", None)
        result = subprocess.run(
            [sys.executable, "main.py", "--profile", "automaintenance", "--module", "2", "--mock", "--json"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("html", json.loads(result.stdout))

    def test_full_profile_mock_without_credentials(self):
        env = os.environ.copy()
        env.pop("BLOG_PROFILE", None)
        env.pop("BLOGGER_BLOG_ID", None)
        result = subprocess.run(
            [sys.executable, "main.py", "--profile", "automaintenance", "--mock", "--json"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "success")


if __name__ == "__main__":
    unittest.main()
