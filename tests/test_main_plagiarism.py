from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import main
from modules import common


class MainPlagiarismTests(unittest.TestCase):
    def test_flagged_article_is_saved_as_draft_and_marked_for_review(self):
        row = {"D": "A Lisbon Weekend", "__ROW_NUMBER__": 2}
        article = "<p>A previously published article with matching passages.</p>"
        flagged_segment = {
            "segment": "A previously published article with matching passages.",
            "source": "https://example.test/old-article",
            "similarity_score": 0.9,
        }
        filter_module = SimpleNamespace(run=Mock(return_value=row))
        gemini_module = SimpleNamespace(run=Mock(return_value=article))
        photo_module = SimpleNamespace(run=Mock(return_value={"url": "https://photo.test"}))
        document_module = SimpleNamespace(run=Mock(return_value={"id": "doc-id"}))
        blogger_module = SimpleNamespace(
            run=Mock(),
            create_post=Mock(return_value={"id": "draft-id", "status": "DRAFT"}),
        )
        lookup_module = SimpleNamespace(
            run=Mock(return_value={"status": "DRAFT", "blogger_status": "DRAFT"})
        )
        sheets_module = SimpleNamespace(run=Mock(return_value={"mock": True}))
        modules = {
            main.MODULES["1"]: filter_module,
            main.MODULES["2"]: gemini_module,
            main.MODULES["3"]: photo_module,
            main.MODULES["4"]: document_module,
            main.MODULES["5"]: blogger_module,
            main.MODULES["6"]: lookup_module,
            main.MODULES["7"]: sheets_module,
        }

        with patch.object(main.importlib, "import_module", side_effect=modules.get), patch.object(
            common, "setting", return_value="blog-id"
        ), patch.object(
            main,
            "verify_article_uniqueness",
            return_value={
                "is_unique": False,
                "similarity_score": 0.9,
                "flagged_segments": [flagged_segment],
            },
        ), self.assertLogs(main.LOGGER, level="WARNING") as logs:
            result = main.run_pipeline(mock=True)

        blogger_module.run.assert_not_called()
        blogger_module.create_post.assert_called_once_with(
            title="A Lisbon Weekend",
            photo={"url": "https://photo.test"},
            article_html=article,
            status="DRAFT",
            mock=True,
        )
        lookup_module.run.assert_called_once_with(
            post_id="draft-id",
            post_status="DRAFT",
            blog_id="blog-id",
            mock=True,
        )
        sheets_module.run.assert_called_once_with(
            row=row,
            published_url=None,
            status="Plagiat à vérifier",
            plagiarism_status="À vérifier",
            mock=True,
        )
        self.assertEqual(result["status"], "plagiarism_review")
        self.assertEqual(result["flagged_segments"], [flagged_segment])
        self.assertTrue(any("Publication automatique bloquée" in message for message in logs.output))
        self.assertTrue(any("old-article" in message for message in logs.output))


if __name__ == "__main__":
    unittest.main()
