import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from modules import common


class ProfileEnvironmentTests(unittest.TestCase):
    def test_loads_selected_profile_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.automaintenance").write_text(
                "PROFILE_TEST_VALUE=automaintenance\n",
                encoding="utf-8",
            )
            with patch.object(common, "PROJECT_ROOT", root), patch.dict(
                os.environ, {}, clear=True
            ):
                loaded = common.load_profile_environment("automaintenance")

                self.assertEqual(loaded, root / ".env.automaintenance")
                self.assertEqual(os.environ["PROFILE_TEST_VALUE"], "automaintenance")

    def test_uses_dotenv_when_no_profile_is_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text("PROFILE_TEST_VALUE=default\n", encoding="utf-8")
            with patch.object(common, "PROJECT_ROOT", root), patch.dict(
                os.environ, {}, clear=True
            ):
                loaded = common.load_profile_environment()

                self.assertEqual(loaded, root / ".env")
                self.assertEqual(os.environ["PROFILE_TEST_VALUE"], "default")

    def test_missing_profile_has_a_clear_error(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(common, "PROJECT_ROOT", Path(directory)):
                with self.assertRaisesRegex(FileNotFoundError, r"\.env\.missing"):
                    common.load_profile_environment("missing")


if __name__ == "__main__":
    unittest.main()
