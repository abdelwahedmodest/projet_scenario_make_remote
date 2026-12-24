"""Module 2 : génère l'article anglais en HTML avec l'API Gemini."""
# Les imports fournissent le client HTTP, les données requises et les paramètres.
import json
import logging
import math
import os
import random
import time

import requests
from modules.common import require_text, setting
from modules.article_metadata import ARTICLE_SCHEMA, is_automaintenance, validate_article

LOGGER = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
SYSTEM_INSTRUCTION = (
    "Tu rédiges des articles éditoriaux structurés. Réponds uniquement avec un objet "
    "JSON conforme au schéma demandé. Le champ html contient un fragment HTML propre "
    "avec des balises h2, h3, p et ul, sans enveloppe html ou body. "
    "Pour Auto Maintenance 360, tout le texte visible du fragment HTML, y compris "
    "les titres et paragraphes, doit être en français."
)


def build_prompt(row: dict) -> str:
    title = require_text(row.get("D") or row.get("Article title"), "Article title")
    destination = require_text(row.get("B") or row.get("Destination / geographic focus"), "Destination")
    continent = require_text(row.get("A") or row.get("Continent"), "Continent")
    theme = require_text(row.get("C") or row.get("Editorial theme"), "Editorial theme")
    angle = require_text(row.get("E") or row.get("Suggested article angle"), "Suggested angle")
    if is_automaintenance():
        language = (
            "Pour Auto Maintenance 360, écris STRICTEMENT en français le titre, "
            "tout le corps HTML, la description et chaque label. Traduis le titre "
            "source si nécessaire. Utilise des labels français explicites, par exemple "
            "« capteurs de vitesse de roue », « système ABS », « voyants de freinage ». "
            "Les sigles techniques usuels peuvent être conservés. N'utilise aucun passage anglais."
        )
    else:
        language = "Rédige en anglais le titre, le corps HTML, la description et les labels."
    return (
        f"{language} Rédige un article complet d'au moins 1 000 mots. "
        "Fournis title, html, description (résumé SEO de 120 à 155 caractères, "
        "espaces compris, en une ou deux phrases complètes) "
        "et labels (3 à 10 expressions distinctes de 2 à 4 mots).\n\n"
        f"Titre source : {title}\nDestination : {destination} ({continent})\n"
        f"Thème : {theme}\nAngle : {angle}"
    )


def is_retryable_response(response: requests.Response) -> bool:
    """Identifie les réponses temporaires ou les quotas épuisés."""
    if response.status_code in RETRYABLE_STATUSES:
        return True
    if response.status_code != 403:
        return False
    error_text = response.text.lower()
    return "quota" in error_text or "resource_exhausted" in error_text


def _timeout_setting(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    try:
        value = float(raw) if raw else default
    except ValueError as error:
        raise ValueError(f"{name} doit être un nombre positif en secondes.") from error
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} doit être un nombre positif en secondes.")
    return value


def _retry_setting(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        retries = int(raw) if raw else default
    except ValueError as error:
        raise ValueError(f"{name} doit être un entier de 0 à 4.") from error
    if not 0 <= retries <= 4:
        raise ValueError(f"{name} doit être un entier de 0 à 4.")
    return retries


def _primary_retries() -> int:
    # Compatibilité avec les profils utilisant encore le nombre total d'essais.
    if not os.getenv("GEMINI_MAX_RETRIES", "").strip():
        raw = os.getenv("GEMINI_MAX_ATTEMPTS", "").strip()
        if raw:
            try:
                attempts = int(raw)
            except ValueError as error:
                raise ValueError("GEMINI_MAX_ATTEMPTS doit être un entier de 1 à 5.") from error
            if not 1 <= attempts <= 5:
                raise ValueError("GEMINI_MAX_ATTEMPTS doit être un entier de 1 à 5.")
            return attempts - 1
    return _retry_setting("GEMINI_MAX_RETRIES", 2)


def _request_gemini(
    request_data: dict, api_key: str, session: requests.Session
) -> requests.Response:
    """Réessaie les erreurs temporaires avec un nombre borné d'essais par modèle."""
    primary = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", "").strip()
    models = [primary] + ([fallback] if fallback and fallback != primary else [])
    timeout = (
        _timeout_setting("GEMINI_CONNECT_TIMEOUT", 5),
        _timeout_setting("GEMINI_READ_TIMEOUT", 28),
    )
    primary_attempts = 1 + _primary_retries()
    fallback_attempts = 1 + _retry_setting("GEMINI_FALLBACK_MAX_RETRIES", 0)
    last_error = None
    for model_index, model in enumerate(models):
        max_attempts = primary_attempts if model_index == 0 else fallback_attempts
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )
        for attempt in range(1, max_attempts + 1):
            try:
                response = session.post(
                    endpoint, headers={"x-goog-api-key": api_key},
                    json=request_data, timeout=timeout,
                )
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as error:
                last_error = error
                LOGGER.warning("Gemini modèle=%s tentative=%s/%s HTTP=indisponible (%s)",
                               model, attempt, max_attempts, type(error).__name__)
            else:
                LOGGER.log(logging.INFO if response.ok else logging.WARNING,
                           "Gemini modèle=%s tentative=%s/%s HTTP=%s",
                           model, attempt, max_attempts, response.status_code)
                if response.ok:
                    return response
                if not is_retryable_response(response):
                    response.raise_for_status()
                last_error = response
            if attempt < max_attempts:
                delay = 2 ** attempt + random.uniform(0, 1)
                LOGGER.warning("Gemini modèle=%s nouvelle tentative dans %.1f s", model, delay)
                time.sleep(delay)
        LOGGER.warning("Gemini modèle=%s indisponible après %s tentatives.", model, max_attempts)
    if isinstance(last_error, requests.Response):
        last_error.raise_for_status()
    if last_error is not None:
        raise last_error
    raise RuntimeError("Aucune réponse reçue de Gemini.")


def generate_article(row: dict, mock: bool = False) -> dict:
    """Demande à Gemini un article et renvoie uniquement son contenu textuel."""
    # Le prompt est aussi validé en mode simulé pour vérifier les données d'entrée.
    prompt = build_prompt(row)
    # Le mock évite tout coût API tout en donnant un contenu HTML exploitable en test.
    if mock:
        sample = {
            "title": "Conseils pour entretenir sa voiture au quotidien",
            "html": "<h2>Entretien courant</h2><p>Vérifiez régulièrement les niveaux de votre voiture.</p>",
            "description": "Découvrez comment entretenir votre voiture au quotidien grâce à des vérifications simples des niveaux et des éléments essentiels.",
            "labels": ["entretien automobile", "conseils pratiques", "entretien du véhicule"],
        } if is_automaintenance() else {
            "title": "A thoughtful weekend in Lisbon",
            "html": "<h2>Lisbon</h2><p>Explore the city on foot.</p>",
            "description": "Explore Lisbon on foot with practical ideas for a relaxed weekend, from neighborhood walks to local sights and easy travel planning.",
            "labels": ["Lisbon", "travel", "weekend"],
        }
        return validate_article(sample, french=is_automaintenance())
    # La clé API est conservée dans .env et jamais inscrite dans le code source.
    api_key = setting("GEMINI_API_KEY")
    # La requête contient l'instruction système et le prompt utilisateur séparément.
    request_data = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": ARTICLE_SCHEMA},
    }
    with requests.Session() as session:
        response = _request_gemini(request_data, api_key, session)
        try:
            return _parse_generated_article(response)
        except ValueError as error:
            reason = str(error)
            LOGGER.warning("Réponse Gemini invalide, nouvelle tentative de correction : %s", reason)

        # Une seule nouvelle demande pour éviter de publier un article incomplet.
        correction = (
            prompt + "\nCorrection requise. Retourne un JSON complet conforme au schéma. "
            f"Motif du rejet précédent : {reason} "
            "La description doit faire 120 à 155 caractères, espaces compris. "
            "Respecte la langue du profil et renseigne tous les champs. "
            + ("Pour Auto Maintenance 360, rédige tout le texte visible du bloc HTML "
               "en français, y compris les titres, paragraphes et labels techniques. "
               if is_automaintenance() else "Rédige le contenu en anglais. ")
        )
        retry_data = {
            **request_data,
            "contents": [{"role": "user", "parts": [{"text": correction}]}],
        }
        retry = _request_gemini(retry_data, api_key, session)
        try:
            return _parse_generated_article(retry)
        except ValueError as error:
            raise RuntimeError("Article Gemini invalide après correction.") from error


def _parse_generated_article(response: requests.Response) -> dict:
    """Valide le JSON et répare la description avant toute publication."""
    try:
        article = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(article)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValueError("Réponse Gemini sans JSON d’article exploitable.") from error
    return validate_article(data, french=is_automaintenance())


def run(row: dict | None = None, mock: bool = False) -> dict:
    """Point d'entrée du module, avec ligne de démonstration autonome."""
    # Une ligne de test cohérente permet d'exécuter le module indépendamment.
    sample = row or {
        "A": "Europe", "B": "Lisbon", "C": "Slow travel",
        "D": "A Weekend in Lisbon", "E": "A relaxed weekend itinerary",
    }
    # Le contenu généré est directement transmis à l'étape suivante.
    return generate_article(sample, mock=mock)
