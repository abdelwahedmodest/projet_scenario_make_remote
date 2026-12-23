"""Contrat des métadonnées éditoriales entre Gemini et Blogger."""

import os
import re
from html import unescape

from langdetect import DetectorFactory, detect_langs
from langdetect.lang_detect_exception import LangDetectException

DetectorFactory.seed = 0

ARTICLE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "html": {"type": "STRING"},
        "description": {"type": "STRING"},
        "labels": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["title", "html", "description", "labels"],
}


def is_automaintenance() -> bool:
    return os.getenv("BLOG_PROFILE", "").strip().casefold() == "automaintenance"


def validate_french(text: str, field: str) -> None:
    """Refuse les champs dont la langue détectée est incertaine ou non française."""
    plain = unescape(re.sub(r"<[^>]*>", " ", text)).strip()
    try:
        languages = detect_langs(plain)
    except LangDetectException as exc:
        raise ValueError(f"Langue indéterminée pour {field}.") from exc
    if not languages or languages[0].lang != "fr" or languages[0].prob < 0.8:
        raise ValueError(f"Le français est requis pour {field}.")


def validate_article(data: dict, *, french: bool = False) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Un objet JSON est requis.")
    result = {}
    for key in ("title", "html", "description"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Champ obligatoire invalide : {key}.")
        result[key] = value.strip()
    if not 40 <= len(result["description"]) <= 160:
        raise ValueError("La description doit contenir de 40 à 160 caractères.")
    body = result["html"].lower()
    if any(part in body for part in ("<html", "<body", "```")):
        raise ValueError("Le corps doit être un fragment HTML sans Markdown.")
    labels = data.get("labels")
    if not isinstance(labels, list) or not 3 <= len(labels) <= 10:
        raise ValueError("Il faut 3 à 10 labels.")
    if any(not isinstance(label, str) or not label.strip() for label in labels):
        raise ValueError("Label vide ou invalide.")
    labels = [label.strip() for label in labels]
    if len({label.casefold() for label in labels}) != len(labels):
        raise ValueError("Les labels doivent être distincts.")
    result["labels"] = labels
    if french:
        for key in ("title", "html", "description"):
            validate_french(result[key], key)
        for label in labels:
            validate_french(label, "label")
        blocks = re.findall(
            r"<(?:p|h[1-6]|li)\b[^>]*>(.*?)</(?:p|h[1-6]|li)>",
            result["html"], flags=re.IGNORECASE | re.DOTALL,
        )
        for block in blocks:
            if len(unescape(re.sub(r"<[^>]*>", " ", block)).strip()) >= 20:
                validate_french(block, "bloc HTML")
    return result
