import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from dotenv import dotenv_values

import gui_app
from gui_app import parse_publish_interval


class PublishIntervalValidationTests(unittest.TestCase):
    def test_accepts_positive_integer_minutes(self):
        self.assertEqual(parse_publish_interval("1"), 1)
        self.assertEqual(parse_publish_interval(" 60 "), 60)

    def test_rejects_non_integer_or_non_positive_values(self):
        for value in ("", "0", "-1", "+1", "1.5", "1e2", "60 minutes"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_publish_interval(value)

    def test_saves_interval_to_env_and_process_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            app = gui_app.ScenarioApp.__new__(gui_app.ScenarioApp)
            app.interval_var = Mock()
            with patch.object(gui_app, "ENV_FILE", env_path), patch.dict(os.environ):
                self.assertTrue(app._save_interval(15))
                self.assertEqual(os.environ["PUBLISH_INTERVAL_MINUTES"], "15")
                self.assertEqual(
                    dotenv_values(env_path)["PUBLISH_INTERVAL_MINUTES"],
                    "15",
                )
            app.interval_var.set.assert_called_once_with("15")


class OAuthConfigurationTests(unittest.TestCase):
    def test_resource_ids_have_no_embedded_gui_defaults(self):
        for key in ("GOOGLE_SHEETS_ID", "GOOGLE_DRIVE_FOLDER_ID", "BLOGGER_BLOG_ID"):
            with self.subTest(key=key):
                self.assertEqual(gui_app.FIELD_SPECS[key].default, "")

    def test_existing_oauth_token_does_not_require_client_secret_fields(self):
        class FieldValue:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

        with tempfile.TemporaryDirectory() as directory:
            token_file = Path(directory) / "token.json"
            token_file.write_text("{}", encoding="utf-8")
            app = gui_app.ScenarioApp.__new__(gui_app.ScenarioApp)
            app.field_vars = {
                key: FieldValue(value)
                for key, value in {
                    "GOOGLE_SHEETS_ID": "sheets-id",
                    "GOOGLE_SHEET_NAME": "Articles",
                    "GEMINI_API_KEY": "gemini-key",
                    "UNSPLASH_ACCESS_KEY": "unsplash-key",
                    "GOOGLE_DRIVE_FOLDER_ID": "drive-folder",
                    "BLOGGER_BLOG_ID": "blog-id",
                    "GOOGLE_OAUTH_CLIENT_ID": "",
                    "GOOGLE_OAUTH_CLIENT_SECRET": "",
                    "GOOGLE_SERVICE_ACCOUNT_FILE": "",
                    "GOOGLE_TOKEN_FILE": str(token_file),
                }.items()
            }

            with patch.object(gui_app, "PROJECT_ROOT", Path(directory)):
                self.assertTrue(app._validate_pipeline(mock=False))

    def test_missing_token_requires_desktop_oauth_client_fields(self):
        class FieldValue:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

        app = gui_app.ScenarioApp.__new__(gui_app.ScenarioApp)
        values = {
            "GOOGLE_SHEETS_ID": "sheets-id",
            "GOOGLE_SHEET_NAME": "Articles",
            "GEMINI_API_KEY": "gemini-key",
            "UNSPLASH_ACCESS_KEY": "unsplash-key",
            "GOOGLE_DRIVE_FOLDER_ID": "drive-folder",
            "BLOGGER_BLOG_ID": "blog-id",
            "BLOGGER_POST_STATUS": "DRAFT",
            "GOOGLE_OAUTH_CLIENT_ID": "",
            "GOOGLE_OAUTH_CLIENT_SECRET": "",
            "GOOGLE_SERVICE_ACCOUNT_FILE": "",
            "GOOGLE_TOKEN_FILE": "missing-token.json",
        }
        app.field_vars = {key: FieldValue(value) for key, value in values.items()}
        app.root = None

        with patch.object(gui_app, "PROJECT_ROOT", Path.cwd()), patch.object(
            gui_app.messagebox, "showwarning"
        ) as showwarning:
            self.assertFalse(app._validate_pipeline(mock=False))

        self.assertIn("ID client OAuth Google", showwarning.call_args.args[1])
        self.assertIn("Secret client OAuth Google", showwarning.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
