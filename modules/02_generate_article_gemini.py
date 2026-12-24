"""Module 2 : génère l'article anglais en HTML avec l'API Gemini."""
# Les imports fournissent le client HTTP, les données requises et les paramètres.
import json
import logging
import os
import random
import time

import requests
from modules.common import require_text, setting
from modules.article_metadata import ARTICLE_SCHEMA, is_automaintenance, validate_article

LOGGER = logging.getLogger(__name__)

# Le modèle suit exactement celui déclaré dans le blueprint Make.
MODEL_NAME = "gemini-3.5-flash-lite"
MAX_ATTEMPTS = 4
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


def _request_gemini(request_data: dict, api_key: str) -> requests.Response:
    """Réessaie les erreurs temporaires puis utilise le modèle de secours."""
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.8-flash").strip()
    models = [MODEL_NAME]
    if fallback and fallback != MODEL_NAME:
        models.append(fallback)
    last_error = None
    for model in models:
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = requests.post(
                    endpoint, headers={"x-goog-api-key": api_key},
                    json=request_data, timeout=(10, 60),
                )
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as error:
                last_error = error
                LOGGER.warning("Gemini modèle=%s tentative=%s HTTP=indisponible (%s)",
                               model, attempt, type(error).__name__)
            else:
                LOGGER.log(logging.INFO if response.ok else logging.WARNING,
                           "Gemini modèle=%s tentative=%s HTTP=%s",
                           model, attempt, response.status_code)
                if response.ok:
                    return response
                if not is_retryable_response(response):
                    response.raise_for_status()
                last_error = response
            if attempt < MAX_ATTEMPTS:
                delay = 2 ** attempt + random.uniform(0, 1)
                LOGGER.warning("Gemini modèle=%s nouvelle tentative dans %.1f s", model, delay)
                time.sleep(delay)
        LOGGER.warning("Gemini modèle=%s indisponible après %s tentatives.", model, MAX_ATTEMPTS)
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
    response = _request_gemini(request_data, api_key)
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
    retry = _request_gemini(retry_data, api_key)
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
