"""Contrat des métadonnées éditoriales entre Gemini et Blogger."""

import os
import re
from html.parser import HTMLParser

from langdetect import DetectorFactory, detect_langs
from langdetect.lang_detect_exception import LangDetectException
from wordfreq import zipf_frequency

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


class _VisibleText(HTMLParser):
    """Collecte le texte sans les attributs ni les éléments non éditoriaux."""

    _hidden = {"script", "style", "template", "head", "noscript"}
    _void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in self._void:
            self.stack.append((tag, tag in self._hidden or any(k == "hidden" for k, _ in attrs)))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if not any(hidden for _, hidden in self.stack):
            self.parts.append(data)


def visible_text(html: str) -> str:
    parser = _VisibleText()
    parser.feed(html)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def validate_french(text: str, field: str) -> None:
    """Détecte la langue sur un texte suffisamment long pour être interprétable."""
    plain = visible_text(text)
    words = re.findall(r"[^\W\d_]+", plain, flags=re.UNICODE)
    # Les marques, sigles et titres courts donnent des résultats instables.
    if len(words) < 5 or sum(map(len, words)) < 25:
        return
    try:
        languages = detect_langs(plain)
    except LangDetectException as exc:
        raise ValueError(f"Langue indéterminée pour {field}.") from exc
    if not languages or (languages[0].lang != "fr" and languages[0].prob >= 0.8):
        raise ValueError(f"Le français est requis pour {field}.")


# Les sigles techniques restent identiques dans plusieurs langues.
TECHNICAL_ACRONYMS = {"ABS", "ESP", "EBD", "OBD", "OBDII", "ECU", "TPMS", "SUV", "LED"}


def validate_french_label(label: str) -> None:
    """Contrôle lexical des expressions courtes, pour lesquelles langdetect est instable."""
    words = re.findall(r"[^\W\d_]+", label, flags=re.UNICODE)
    has_french_word = False
    for word in words:
        if word in TECHNICAL_ACRONYMS or len(word) < 2:
            continue
        fr = zipf_frequency(word.lower(), "fr")
        en = zipf_frequency(word.lower(), "en")
        if en >= 3.0 and en - fr >= 1.2:
            raise ValueError(f"Label non français à reformuler : {label[:80]}.")
        if fr >= 2.5 or fr - en >= 1.0:
            has_french_word = True
    if not words or (not has_french_word and not all(
        word in TECHNICAL_ACRONYMS for word in words
    )):
        raise ValueError(f"Label de langue incertaine à reformuler : {label[:80]}.")


def normalize_description(value: object, *, title: str, french: bool = False) -> str:
    """Répare la longueur sans couper un mot et conserve un résumé déterministe."""
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if len(text) < 40:
        if french:
            supplement = f"Découvrez les points essentiels de l’article « {title} »."
        else:
            supplement = f"Read the key points in the article “{title}”."
        text = f"{text.rstrip(' .…')}. {supplement}" if text else supplement

    if len(text) > 160:
        boundary = text.rfind(" ", 0, 161)
        text = text[:boundary].rstrip(" ,;:-") if boundary >= 40 else ""

    if not 40 <= len(text) <= 160:
        text = (
            "Retrouvez les informations et les points essentiels présentés dans cet article."
            if french else
            "Read the information and key points presented in this article."
        )
    return text


def validate_article(data: dict, *, french: bool = False) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Un objet JSON est requis.")
    result = {}
    for key in ("title", "html"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Champ obligatoire invalide : {key}.")
        result[key] = value.strip()
    result["description"] = normalize_description(
        data.get("description"), title=result["title"], french=french
    )
    if not 40 <= len(result["description"]) <= 160:
        raise ValueError("La description doit contenir de 40 à 160 caractères.")
    if not visible_text(result["html"]):
        raise ValueError("Le corps HTML doit contenir du texte visible.")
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
            validate_french_label(label)
        blocks = re.findall(
            r"<(?:p|h[1-6]|li)\b[^>]*>(.*?)</(?:p|h[1-6]|li)>",
            result["html"], flags=re.IGNORECASE | re.DOTALL,
        )
        for block in blocks:
            plain_block = visible_text(block)
            if len(plain_block.split()) >= 15 and len(plain_block) >= 100:
                validate_french(block, "bloc HTML")
    return result
