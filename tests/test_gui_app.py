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


if __name__ == "__main__":
    unittest.main()
