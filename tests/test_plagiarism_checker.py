import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plagiarism_checker import record_published_article, verify_article_uniqueness


class PlagiarismCheckerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.corpus_path = Path(self.temporary_directory.name) / "corpus.json"
        self.environment = patch.dict(
            os.environ,
            {"PLAGIARISM_CORPUS_PATH": str(self.corpus_path)},
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.addCleanup(self.temporary_directory.cleanup)

    def test_detects_matching_paragraph_and_reports_its_source(self):
        published_article = (
            "<h2>Walk through historic Lisbon</h2>"
            "<p>Discover the quiet streets and historic neighborhoods of Lisbon "
            "while learning about its architecture and local traditions.</p>"
        )
        self.corpus_path.parent.mkdir(parents=True, exist_ok=True)
        self.corpus_path.write_text(
            json.dumps(
                [
                    {
                        "title": "Lisbon guide",
                        "source": "https://example.test/lisbon",
                        "content": published_article,
                    }
                ]
            ),
            encoding="utf-8",
        )

        result = verify_article_uniqueness(published_article)

        self.assertFalse(result["is_unique"])
        self.assertEqual(result["similarity_score"], 1.0)
        self.assertEqual(
            result["flagged_segments"][0]["source"],
            "https://example.test/lisbon",
        )
        self.assertTrue(
            any(
                "historic neighborhoods" in flagged["segment"]
                for flagged in result["flagged_segments"]
            )
        )

    def test_unrelated_article_is_unique_and_published_articles_are_persisted(self):
        published_article = (
            "<p>Discover the quiet streets and historic neighborhoods of Lisbon "
            "while learning about its architecture and local traditions.</p>"
        )
        record_published_article(
            published_article,
            title="Lisbon guide",
            source="https://example.test/lisbon",
        )

        result = verify_article_uniqueness(
            "<p>Explore the dramatic mountain paths, alpine lakes, and remote "
            "villages of the northern countryside.</p>"
        )

        self.assertTrue(result["is_unique"])
        self.assertEqual(result["flagged_segments"], [])
        self.assertEqual(len(json.loads(self.corpus_path.read_text(encoding="utf-8"))), 1)

    def test_rejects_invalid_threshold_and_corrupt_corpus(self):
        with self.assertRaises(ValueError):
            verify_article_uniqueness("<p>Some meaningful article content.</p>", threshold=1.1)

        self.corpus_path.write_text("{invalid json", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "Impossible de lire le corpus"):
            verify_article_uniqueness("<p>Some meaningful article content.</p>")


if __name__ == "__main__":
    unittest.main()
