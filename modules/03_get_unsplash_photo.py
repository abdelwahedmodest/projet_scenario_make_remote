"""Module 3 : récupère une photographie paysage Unsplash et son attribution."""
import unicodedata

# requests effectue l'appel HTTPS à l'API Unsplash.
import requests
# Les helpers valident la destination et la clé stockée dans l'environnement.
from modules.common import require_text, setting


def _simplify_query(query: str) -> str:
    """Normalise apostrophes, accents et espaces pour les recherches de repli."""
    query = query.replace("’", "'")
    query = unicodedata.normalize("NFKD", query)
    query = "".join(character for character in query if not unicodedata.combining(character))
    return " ".join(query.split())


def get_photo(destination: str, mock: bool = False) -> dict:
    """Recherche une photo de paysage et retourne URL et informations de crédit."""
    # La destination est exigée pour éviter une requête Unsplash vide.
    destination = require_text(destination, "Destination")
    # Les données fictives rendent les tests indépendants de tout compte externe.
    if mock:
        return {
            "url": "https://images.unsplash.com/photo-1555881400-74d7acaacd8b",
            "credit": "Photo de démonstration — Unsplash",
            "photographer": "Demo photographer",
            "photographer_url": "https://unsplash.com/",
        }
    # La clé Unsplash est lue depuis la configuration locale.
    access_key = setting("UNSPLASH_ACCESS_KEY")
    simplified_query = _simplify_query(f"{destination} landscape")
    queries = list(
        dict.fromkeys(
            [
                f"{destination} landscape",
                simplified_query,
                simplified_query.replace("'", ""),
                "Ivory Coast landscape",
                "West Africa landscape",
                "travel landscape",
            ]
        )
    )
    headers = {"Authorization": f"Client-ID {access_key}"}
    response = None
    used_search_endpoint = False
    for query in queries:
        # L'API random peut renvoyer 404 si aucun résultat ne correspond à la requête.
        response = requests.get(
            "https://api.unsplash.com/photos/random",
            params={"query": query, "orientation": "landscape", "count": 1},
            headers=headers,
            timeout=30,
        )
        if response.status_code != 404:
            response.raise_for_status()
            break
    else:
        # La recherche tolère davantage de variations que l'endpoint aléatoire.
        used_search_endpoint = True
        response = requests.get(
            "https://api.unsplash.com/search/photos",
            params={
                "query": simplified_query,
                "orientation": "landscape",
                "per_page": 1,
            },
            headers=headers,
            timeout=30,
        )
        response.raise_for_status()

    payload = response.json()
    if used_search_endpoint:
        results = payload.get("results", []) if isinstance(payload, dict) else []
        if not results:
            raise RuntimeError(
                f"Aucune photo Unsplash trouvée pour {simplified_query!r} après les replis."
            )
        photo = results[0]
    else:
        photo = payload[0] if isinstance(payload, list) and payload else payload
    # L'URL régulière est celle demandée par le scénario Make.
    try:
        photo_url = photo["urls"]["regular"]
    except (KeyError, TypeError) as error:
        raise RuntimeError(f"Réponse Unsplash sans urls.regular : {payload}") from error
    # Les champs d'attribution sont optionnels dans la réponse de l'API.
    user = photo.get("user", {})
    # Les liens UTM respectent les directives d'attribution Unsplash.
    photographer_url = user.get("links", {}).get("html", "")
    if photographer_url:
        photographer_url += "?utm_source=travel_blogger&utm_medium=referral"
    # Les données uniformisées facilitent les modules Docs et Blogger.
    return {
        "url": photo_url,
        "credit": f"Photo par {user.get('name', 'photographe Unsplash')} / Unsplash",
        "photographer": user.get("name", ""),
        "photographer_url": photographer_url,
    }


def run(row: dict | None = None, mock: bool = False) -> dict:
    """Point d'entrée du module, lisant la destination dans la colonne B."""
    # Une destination d'exemple est utilisée pour le lancement indépendant.
    sample = row or {"B": "Lisbon"}
    # Les noms de colonnes descriptifs sont aussi acceptés pour les appels externes.
    destination = sample.get("B") or sample.get("Destination / geographic focus")
    # La photo et ses crédits sont remis à l'orchestrateur.
    return get_photo(destination, mock=mock)
