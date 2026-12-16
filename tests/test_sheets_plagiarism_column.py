import importlib
import unittest
from unittest.mock import Mock, patch


update_module = importlib.import_module("modules.07_update_sheets_row")


class PlagiarismColumnTests(unittest.TestCase):
    def setUp(self):
        self.sheets = Mock()
        self.values = self.sheets.spreadsheets.return_value.values.return_value
        self.settings = {"GOOGLE_SHEETS_ID": "spreadsheet-id", "GOOGLE_SHEET_NAME": "Articles"}

    def _run_update(self, headers, published_url=None):
        self.values.get.return_value.execute.return_value = {"values": [headers]}
        self.values.update.return_value.execute.side_effect = [
            {"updatedCells": 1},
            {"updatedCells": 1},
            {"updatedCells": 1},
        ]
        with patch.object(update_module, "google_api", return_value=self.sheets), patch.object(
            update_module, "setting", side_effect=self.settings.get
        ):
            return update_module.update_row(
                row_number=2,
                published_url=published_url,
                status="Plagiat à vérifier",
                plagiarism_status="À vérifier",
            )

    def test_appends_header_and_flag_after_existing_columns(self):
        headers = [
            "Continent",
            "Destination",
            "Thème",
            "Titre",
            "Angle",
            "Status",
            "Published URL",
            "PartageFB",
            "Autre champ",
        ]

        result = self._run_update(headers)

        self.assertEqual(
            [call.kwargs["range"] for call in self.values.update.call_args_list],
            ["'Articles'!J1", "'Articles'!F2", "'Articles'!J2"],
        )
        self.assertEqual(self.values.update.call_args_list[0].kwargs["body"], {
            "values": [["Plagiat"]]
        })
        self.assertEqual(self.values.update.call_args_list[2].kwargs["body"], {
            "values": [["À vérifier"]]
        })
        self.assertEqual(result["plagiarism_column"], "J")

    def test_reuses_existing_plagiarism_header_without_adding_a_column(self):
        headers = ["Continent", "Destination", "Status", "Published URL", "Plagiat"]

        result = self._run_update(headers, published_url="https://example.test/post")

        ranges = [call.kwargs["range"] for call in self.values.update.call_args_list]
        self.assertEqual(ranges, ["'Articles'!F2:G2", "'Articles'!E2"])
        self.assertEqual(result["plagiarism_column"], "E")


if __name__ == "__main__":
    unittest.main()
