"""Module 3 : récupère une photographie paysage Unsplash et son attribution."""
# requests effectue l'appel HTTPS à l'API Unsplash.
import requests
# Les helpers valident la destination et la clé stockée dans l'environnement.
from modules.common import require_text, setting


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
    # L'API choisit une photo unique en orientation paysage selon le blueprint.
    response = requests.get(
        "https://api.unsplash.com/photos/random",
        params={"query": f"{destination} landscape", "orientation": "landscape", "count": 1},
        headers={"Authorization": f"Client-ID {access_key}"},
        timeout=30,
    )
    # Tout code HTTP en erreur interrompt le pipeline sans faux résultat de secours.
    response.raise_for_status()
    # L'endpoint random peut rendre un objet ou une liste selon le paramètre count.
    payload = response.json()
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
