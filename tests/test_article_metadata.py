"""Tests de normalisation des descriptions éditoriales."""

import unittest

from modules.article_metadata import normalize_description, validate_article, validate_french_label


class FrenchLabelTests(unittest.TestCase):
    def test_short_french_and_technical_labels(self):
        for label in ("système ABS", "capteurs de vitesse de roue", "voyants de freinage",
                      "maintenance automobile", "ABS"):
            with self.subTest(label=label):
                validate_french_label(label)

    def test_english_and_mixed_labels_are_rejected(self):
        for label in ("wheel speed sensors", "warning light", "capteurs wheel speed"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                validate_french_label(label)


class DescriptionTests(unittest.TestCase):
    def test_short_french_description_is_completed(self):
        result = normalize_description(
            "  Vidange  ", title="Conseils pour entretenir sa voiture au quotidien", french=True
        )
        self.assertGreaterEqual(len(result), 40)
        self.assertLessEqual(len(result), 160)
        self.assertIn("voiture", result)

    def test_long_french_description_is_cut_at_word_boundary(self):
        original = "Les vérifications régulières contribuent à bien entretenir votre voiture. " * 5
        result = normalize_description(original, title="Entretien", french=True)
        self.assertLessEqual(len(result), 160)
        self.assertGreaterEqual(len(result), 40)
        self.assertTrue(original.startswith(result))
        self.assertEqual(original[len(result)], " ")

    def test_valid_french_description_only_normalizes_whitespace(self):
        original = "Découvrez les vérifications courantes pour entretenir votre voiture au quotidien."
        result = normalize_description("  " + original.replace(" ", "  ") + "\n", title="Entretien", french=True)
        self.assertEqual(result, original)

    def test_missing_or_unbroken_description_has_valid_fallback(self):
        for value in (None, "", "x" * 200):
            with self.subTest(value=value):
                result = normalize_description(value, title="Entretien automobile", french=True)
                self.assertTrue(40 <= len(result) <= 160)

    def test_article_validates_repaired_french_description(self):
        article = {
            "title": "Conseils pour entretenir sa voiture au quotidien",
            "html": "<h2>Entretien courant</h2><p>Vérifiez régulièrement les niveaux de votre voiture.</p>",
            "description": "Vidange",
            "labels": ["entretien automobile", "conseils pratiques", "entretien du véhicule"],
        }
        result = validate_article(article, french=True)
        self.assertTrue(40 <= len(result["description"]) <= 160)


if __name__ == "__main__":
    unittest.main()
