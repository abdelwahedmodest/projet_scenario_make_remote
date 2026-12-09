import io
import logging
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import scheduler


class SchedulerTests(unittest.TestCase):
    def test_load_environment_selects_profile_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env.automaintenance").write_text(
                "SCHEDULER_PROFILE_TEST=automaintenance\n",
                encoding="utf-8",
            )
            with patch.object(scheduler, "PROJECT_DIR", root), patch.dict(
                os.environ, {}, clear=True
            ):
                scheduler.load_environment("automaintenance")

                self.assertEqual(
                    os.environ["SCHEDULER_PROFILE_TEST"],
                    "automaintenance",
                )

    def test_interval_defaults_and_rejects_non_positive_values(self):
        self.assertEqual(scheduler.get_publish_interval({}), 60)
        self.assertEqual(scheduler.get_publish_interval({"PUBLISH_INTERVAL_MINUTES": "15"}), 15)
        with self.assertLogs(scheduler.LOGGER, level="WARNING"):
            self.assertEqual(
                scheduler.get_publish_interval({"PUBLISH_INTERVAL_MINUTES": "0"}),
                60,
            )

    @patch("scheduler.subprocess.Popen")
    def test_run_main_logs_output_and_return_code(self, popen):
        process = Mock()
        process.stdout = io.StringIO("article créé\n")
        process.stderr = io.StringIO("avertissement\n")
        process.wait.return_value = 2
        process.returncode = 2
        popen.return_value = process

        with self.assertLogs(scheduler.LOGGER, level=logging.INFO) as captured:
            scheduler.run_main(threading.Event())

        self.assertEqual(
            popen.call_args.args[0],
            [scheduler.sys.executable, "main.py", "--json"],
        )
        self.assertTrue(any("Code de retour de main.py : 2" in line for line in captured.output))
        self.assertTrue(any("article créé" in line for line in captured.output))
        self.assertTrue(any("avertissement" in line for line in captured.output))

    @patch("scheduler.subprocess.Popen")
    def test_run_main_passes_selected_profile_to_child(self, popen):
        process = Mock()
        process.stdout = io.StringIO("")
        process.stderr = io.StringIO("")
        process.wait.return_value = None
        process.returncode = 0
        popen.return_value = process

        scheduler.run_main(threading.Event(), profile="automaintenance")

        self.assertEqual(
            popen.call_args.args[0],
            [
                scheduler.sys.executable,
                "main.py",
                "--json",
                "--profile",
                "automaintenance",
            ],
        )

    @patch("scheduler.subprocess.Popen")
    def test_run_main_terminates_child_when_shutdown_is_requested(self, popen):
        process = Mock()
        process.stdout = io.StringIO("")
        process.stderr = io.StringIO("")
        process.wait.side_effect = [
            subprocess.TimeoutExpired("main.py", 0.25),
            None,
        ]
        process.returncode = -15
        popen.return_value = process
        stop_event = threading.Event()
        stop_event.set()

        scheduler.run_main(stop_event)

        process.terminate.assert_called_once_with()
        self.assertEqual(process.wait.call_count, 2)

    @patch("scheduler.sys.stdin", io.StringIO("STOP\n"))
    def test_control_stdin_requests_a_clean_shutdown(self):
        stop_event = threading.Event()

        scheduler._watch_stdin_for_shutdown(stop_event)

        self.assertTrue(stop_event.is_set())


if __name__ == "__main__":
    unittest.main()
