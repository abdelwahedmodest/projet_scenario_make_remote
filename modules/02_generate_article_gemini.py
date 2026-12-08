"""Module 2 : génère l'article anglais en HTML avec l'API Gemini."""
# Les imports fournissent le client HTTP, les données requises et les paramètres.
import logging
import time

import requests
from modules.common import require_text, setting

LOGGER = logging.getLogger(__name__)

# Le modèle suit exactement celui déclaré dans le blueprint Make.
MODEL_NAME = "gemini-3.5-flash-lite"
# L'ordre des modèles de secours privilégie les modèles rapides avant les autres.
FALLBACK_MODELS = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
)
# L'instruction système impose un HTML de blog propre, sans document HTML complet.
SYSTEM_INSTRUCTION = (
    "Tu es un rédacteur web expert en tourisme et voyage. Tu écris des articles "
    "captivants, bien structurés pour le SEO, avec un ton inspirant et des conseils "
    "pratiques concrets. Tu réponds uniquement avec le contenu HTML demandé, sans "
    "texte d'introduction ni balises markdown ```html. Utilise des balises <h2>, "
    "<h3>, <p> et <ul> lorsque pertinent, et n'inclus aucune balise <html> ou <body>."
)


def build_prompt(row: dict) -> str:
    """Compose le prompt fidèle au blueprint à partir des colonnes de la feuille."""
    # Les champs du blueprint sont A=Continent, B=Destination, C=Thème, D=Titre et E=Angle.
    # Les en-têtes alternatifs descriptifs sont aussi acceptés pour les appels externes.
    title = require_text(row.get("D") or row.get("Article title"), "Article title")
    destination = require_text(row.get("B") or row.get("Destination / geographic focus"), "Destination")
    continent = require_text(row.get("A") or row.get("Continent"), "Continent")
    theme = require_text(row.get("C") or row.get("Editorial theme"), "Editorial theme")
    angle = require_text(row.get("E") or row.get("Suggested article angle"), "Suggested angle")
    # Le prompt exige l'anglais et un minimum de 1 000 mots, comme le scénario Make.
    return (
        "Write a complete travel blog article in ENGLISH (at least 1,000 words) "
        "as clean HTML using <h2>, <h3>, <p>, and <ul>, without <html>, <body>, "
        "or ```html fences.\n\n"
        f"Original title: {title}\nDestination: {destination} ({continent})\n"
        f"Editorial theme: {theme}\nSuggested angle: {angle}"
    )


def is_quota_or_capacity_error(response: requests.Response) -> bool:
    """Identifie les réponses indiquant une saturation ou un quota épuisé."""
    if response.status_code in {429, 503}:
        return True
    if response.status_code != 403:
        return False
    error_text = response.text.lower()
    return "quota" in error_text or "resource_exhausted" in error_text


def generate_article(row: dict, mock: bool = False) -> str:
    """Demande à Gemini un article et renvoie uniquement son contenu textuel."""
    # Le prompt est aussi validé en mode simulé pour vérifier les données d'entrée.
    prompt = build_prompt(row)
    # Le mock évite tout coût API tout en donnant un contenu HTML exploitable en test.
    if mock:
        return (
            "<h2>A thoughtful weekend in Lisbon</h2>"
            "<p>Discover the city's neighborhoods, food, viewpoints, and practical tips.</p>"
            "<h3>Plan a relaxed itinerary</h3><ul><li>Explore on foot.</li></ul>"
        )
    # La clé API est conservée dans .env et jamais inscrite dans le code source.
    api_key = setting("GEMINI_API_KEY")
    # La requête contient l'instruction système et le prompt utilisateur séparément.
    request_data = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "text/plain"},
    }
    # Le modèle principal est suivi des secours, sans le répéter dans la séquence.
    models = [MODEL_NAME] + [model for model in FALLBACK_MODELS if model != MODEL_NAME]
    for model_index, model in enumerate(models):
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )
        # Une saturation déclenche immédiatement le modèle suivant; les autres
        # erreurs temporaires conservent les reprises avec délai croissant.
        for attempt in range(4):
            response = requests.post(
                endpoint,
                headers={"x-goog-api-key": api_key},
                json=request_data,
                timeout=120,
            )
            if is_quota_or_capacity_error(response):
                break
            if response.status_code not in {500, 502, 504} or attempt == 3:
                break
            time.sleep(2 ** attempt)

        if response.ok:
            break
        if not is_quota_or_capacity_error(response) or model_index == len(models) - 1:
            response.raise_for_status()
        # Le journal indique le modèle indisponible, sans exposer la clé API.
        LOGGER.warning(
            "Gemini %s saturé ou quota atteint (HTTP %s); essai avec %s.",
            model,
            response.status_code,
            models[model_index + 1],
        )
    # Les erreurs HTTP sont remontées avec le corps utile au diagnostic.
    response.raise_for_status()
    # La réponse JSON doit contenir au moins une partie texte.
    payload = response.json()
    try:
        article = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError, TypeError) as error:
        raise RuntimeError(f"Réponse Gemini sans contenu texte exploitable : {payload}") from error
    # L'API est priée de ne pas produire de clôture Markdown; on refuse plutôt que masquer ce défaut.
    if not article or "```html" in article.lower() or "<html" in article.lower() or "<body" in article.lower():
        raise RuntimeError("Gemini a renvoyé un contenu vide ou contenant une enveloppe HTML/Markdown interdite.")
    # Le HTML prêt à être envoyé au document et au brouillon Blogger est renvoyé.
    return article


def run(row: dict | None = None, mock: bool = False) -> str:
    """Point d'entrée du module, avec ligne de démonstration autonome."""
    # Une ligne de test cohérente permet d'exécuter le module indépendamment.
    sample = row or {
        "A": "Europe", "B": "Lisbon", "C": "Slow travel",
        "D": "A Weekend in Lisbon", "E": "A relaxed weekend itinerary",
    }
    # Le contenu généré est directement transmis à l'étape suivante.
    return generate_article(sample, mock=mock)
