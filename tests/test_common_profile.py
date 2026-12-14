import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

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


class GoogleCredentialsTests(unittest.TestCase):
    def test_interactive_flow_uses_desktop_loopback_and_offline_consent(self):
        class FakeCredentials:
            valid = True
            token = "access-token"

            def to_json(self):
                return '{"token": "access-token"}'

        flow = Mock()
        flow.run_local_server.return_value = FakeCredentials()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(common, "PROJECT_ROOT", root), patch.dict(
                os.environ,
                {
                    "GOOGLE_TOKEN_FILE": "token.json",
                    "GOOGLE_OAUTH_CLIENT_ID": "desktop-client",
                    "GOOGLE_OAUTH_CLIENT_SECRET": "desktop-secret",
                },
                clear=True,
            ), patch.object(
                common.InstalledAppFlow,
                "from_client_config",
                return_value=flow,
            ) as create_flow:
                common.google_credentials(allow_service_account=False)

            client_config = create_flow.call_args.args[0]["installed"]
            self.assertEqual(client_config["client_id"], "desktop-client")
            self.assertEqual(client_config["redirect_uris"], ["http://127.0.0.1"])
            flow.run_local_server.assert_called_once_with(
                host="127.0.0.1",
                port=0,
                prompt="consent",
            )
            self.assertTrue((root / "token.json").is_file())

    def test_disables_interactive_oauth_when_configured(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(common, "PROJECT_ROOT", Path(directory)), patch.dict(
                os.environ,
                {
                    "GOOGLE_TOKEN_FILE": "missing-token.json",
                    "GOOGLE_OAUTH_ALLOW_INTERACTIVE": "false",
                },
                clear=True,
            ), patch.object(
                common.Credentials, "from_authorized_user_file", return_value=None
            ), patch.object(common.InstalledAppFlow, "from_client_config") as create_flow:
                with self.assertRaisesRegex(RuntimeError, "flux OAuth interactif est désactivé"):
                    common.google_credentials()

                create_flow.assert_not_called()

    def test_refreshes_and_persists_shared_oauth_credentials(self):
        class FakeCredentials:
            valid = False
            expired = True
            refresh_token = "refresh-token"
            token = "old-token"

            def refresh(self, _request):
                self.valid = True
                self.expired = False
                self.token = "new-token"

            def to_json(self):
                return '{"token": "new-token"}'

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            token_file = root / "token.json"
            token_file.write_text("{}", encoding="utf-8")
            credentials = FakeCredentials()
            with patch.object(common, "PROJECT_ROOT", root), patch.dict(
                os.environ,
                {
                    "GOOGLE_TOKEN_FILE": "token.json",
                    "GOOGLE_OAUTH_ALLOW_INTERACTIVE": "false",
                },
                clear=True,
            ), patch.object(
                common.Credentials,
                "from_authorized_user_file",
                return_value=credentials,
            ):
                loaded = common.google_credentials(allow_service_account=False)

            self.assertIs(loaded, credentials)
            self.assertEqual(token_file.read_text(encoding="utf-8"), '{"token": "new-token"}')

    def test_forced_refresh_reports_google_oauth_error_detail(self):
        class FakeCredentials:
            valid = True
            expired = False
            refresh_token = "refresh-token"

            def refresh(self, _request):
                raise common.RefreshError("invalid_grant from Google")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            token_file = root / "token.json"
            token_file.write_text("{}", encoding="utf-8")
            with patch.object(common, "PROJECT_ROOT", root), patch.dict(
                os.environ,
                {"GOOGLE_TOKEN_FILE": "token.json"},
                clear=True,
            ), patch.object(
                common.Credentials,
                "from_authorized_user_file",
                return_value=FakeCredentials(),
            ):
                with self.assertRaisesRegex(RuntimeError, "invalid_grant from Google"):
                    common.google_credentials(
                        allow_service_account=False,
                        force_refresh=True,
                    )


if __name__ == "__main__":
    unittest.main()
