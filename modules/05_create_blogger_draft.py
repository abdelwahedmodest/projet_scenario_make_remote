"""Module 5 : publie un article Blogger avec une image centrée en en-tête."""
# escape protège le texte du titre dans l'attribut alt HTML.
from html import escape
# Le client Blogger et la configuration Google sont partagés.
from modules.common import google_api, require_text, setting


def build_post_content(title: str, photo: dict, article_html: str) -> str:
    """Retourne le HTML de publication conforme au modèle du blueprint."""
    # Le titre, la photo et l'article sont requis pour obtenir un post complet.
    title = require_text(title, "Article title")
    image_url = require_text(photo.get("url"), "URL Unsplash")
    article_html = require_text(article_html, "Article HTML")
    # L'en-tête conserve l'image centrée et le style défini par Make.
    header = (
        '<div style="text-align:center;margin-bottom:20px;">'
        f'<img src="{escape(image_url, quote=True)}" alt="{escape(title, quote=True)}" '
        'style="max-width:100%;height:auto;border-radius:8px;" /></div>'
    )
    # L'article généré suit directement l'image dans le post Blogger.
    return f"{header}\n\n{article_html}"


def create_post(
    title: str,
    photo: dict,
    article_html: str,
    status: str = "LIVE",
    mock: bool = False,
) -> dict:
    """Crée un post Blogger en direct ou en brouillon et retourne sa réponse."""
    # Le contenu est rendu avant l'appel externe pour isoler les erreurs de données.
    content = build_post_content(title, photo, article_html)
    # Seuls les statuts Blogger pris en charge sont acceptés.
    status = require_text(status, "Blogger post status").upper()
    if status not in {"LIVE", "DRAFT"}:
        raise ValueError("BLOGGER_POST_STATUS doit être LIVE ou DRAFT.")
    # Le mode test représente la réponse Blogger sans créer de ressource distante.
    if mock:
        return {"id": "mock-blogger-post-id", "title": title, "status": status, "content": content}
    # L'ID est configurable, avec le blog Traveling du blueprint comme défaut.
    blog_id = setting("BLOGGER_BLOG_ID", "7160275187958094436")
    # Le client Blogger utilise l'API v3 et nécessite un compte OAuth Google autorisé.
    blogger = google_api("blogger", "v3")
    # L'option isDraft et le statut du post sont gardés cohérents.
    response = blogger.posts().insert(
        blogId=blog_id,
        body={"title": title, "content": content, "labels": [], "status": status},
        isDraft=status == "DRAFT",
    ).execute()
    # L'absence d'ID indique un échec même si l'API n'a pas levé d'exception HTTP.
    if not response.get("id"):
        raise RuntimeError(f"Blogger n'a pas renvoyé l'identifiant du post : {response}")
    # Le statut demandé est la référence si l'API ne le renvoie pas dans sa réponse.
    if not response.get("status"):
        response["status"] = status
    # L'objet complet, incluant l'ID du post, est transmis à l'étape HTTP suivante.
    return response


def create_draft(title: str, photo: dict, article_html: str, mock: bool = False) -> dict:
    """Conserve l'interface historique pour créer explicitement un brouillon."""
    return create_post(title, photo, article_html, status="DRAFT", mock=mock)


def run(row: dict | None = None, photo: dict | None = None, article_html: str | None = None, mock: bool = False) -> dict:
    """Point d'entrée du module, avec publication LIVE par défaut."""
    # Les données factices sont limitées au lancement explicite ou au test de module.
    sample_row = row or {"D": "A Weekend in Lisbon"}
    sample_photo = photo or {"url": "https://images.unsplash.com/demo"}
    sample_article = article_html or "<h2>Lisbon</h2><p>A sample travel article.</p>"
    # Le nom original de l'article reste le titre du post Blogger.
    title = sample_row.get("D") or sample_row.get("Article title")
    # LIVE permet au module HTTP suivant de récupérer une URL publique par défaut.
    status = "LIVE" if mock else setting("BLOGGER_POST_STATUS", "LIVE").upper()
    # La réponse Blogger donne l'identifiant nécessaire à la récupération de l'URL.
    return create_post(title, sample_photo, sample_article, status=status, mock=mock)
