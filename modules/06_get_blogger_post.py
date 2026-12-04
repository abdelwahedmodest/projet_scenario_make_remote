"""Module 6 : récupère les informations d'un post Blogger via l'API v3."""
# La bibliothèque HTTP permet d'envoyer un GET OAuth2 authentifié.
import requests
# Les identifiants sont obtenus avec le scope Blogger à partir de la configuration partagée.
from modules.common import google_credentials, require_text, setting


def get_post(post_id: str, mock: bool = False) -> dict:
    """Récupère la ressource Blogger correspondant à l'identifiant du post."""
    # Un ID manquant ne doit pas produire une URL invalide.
    post_id = require_text(post_id, "Blogger post ID")
    # Le résultat de test reproduit les données utiles renvoyées par l'API.
    if mock:
        return {"id": post_id, "url": "https://example.blogspot.com/2026/01/travel-post.html", "status": "DRAFT"}
    # L'ID du blog configurable reprend la valeur du scénario.
    blog_id = setting("BLOGGER_BLOG_ID", "7160275187958094436")
    # Le chemin et le verbe GET suivent la requête HTTP du blueprint Make.
    endpoint = f"https://www.googleapis.com/blogger/v3/blogs/{blog_id}/posts/{post_id}"
    # L'appel HTTP reçoit les credentials Google sous forme de session authentifiée.
    from google.auth.transport.requests import AuthorizedSession
    session = AuthorizedSession(
        google_credentials(["https://www.googleapis.com/auth/blogger"], allow_service_account=False)
    )
    response = session.get(endpoint, timeout=40)
    # Les erreurs d'autorisation ou de post inexistant sont remontées explicitement.
    response.raise_for_status()
    # La réponse Blogger doit être un objet JSON avec une URL accessible.
    post = response.json()
    if not post.get("url"):
        raise RuntimeError(f"La ressource Blogger ne contient pas d'URL : {post}")
    # Les données complètes sont préservées pour les étapes suivantes et les logs.
    return post


def run(post_id: str | None = None, mock: bool = False) -> dict:
    """Point d'entrée autonome; le pipeline transmet l'ID créé à l'étape précédente."""
    # Un identifiant de test est fourni uniquement pour l'exécution isolée.
    resolved_id = post_id or "mock-blogger-post-id"
    # L'objet post, dont l'URL est requise, est retourné à l'orchestrateur.
    return get_post(resolved_id, mock=mock)
