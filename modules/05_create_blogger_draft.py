"""Module 5 : crée un brouillon Blogger avec une image centrée en en-tête."""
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
    # L'article généré suit directement l'image dans le brouillon Blogger.
    return f"{header}\n\n{article_html}"


def create_draft(title: str, photo: dict, article_html: str, mock: bool = False) -> dict:
    """Crée un brouillon Blogger et retourne sa réponse contenant l'identifiant."""
    # Le contenu est rendu avant l'appel externe pour isoler les erreurs de données.
    content = build_post_content(title, photo, article_html)
    # Le mode test représente la réponse Blogger sans créer un véritable brouillon.
    if mock:
        return {"id": "mock-blogger-post-id", "title": title, "status": "draft", "content": content}
    # L'ID est configurable, avec le blog Traveling du blueprint comme défaut.
    blog_id = setting("BLOGGER_BLOG_ID", "7160275187958094436")
    # Le client Blogger utilise l'API v3 et nécessite un compte OAuth Google autorisé.
    blogger = google_api("blogger", "v3")
    # L'état « draft » correspond exactement au module ActionCreatePost du blueprint.
    response = blogger.posts().insert(
        blogId=blog_id,
        body={"title": title, "content": content, "labels": [], "status": "draft"},
        isDraft=True,
    ).execute()
    # L'absence d'ID indique un échec même si l'API n'a pas levé d'exception HTTP.
    if not response.get("id"):
        raise RuntimeError(f"Blogger n'a pas renvoyé l'identifiant du brouillon : {response}")
    # L'objet complet, incluant l'ID du post, est transmis à l'étape HTTP suivante.
    return response


def run(row: dict | None = None, photo: dict | None = None, article_html: str | None = None, mock: bool = False) -> dict:
    """Point d'entrée du module, utilisable isolément ou par le pipeline."""
    # Les données factices sont limitées au lancement explicite ou au test de module.
    sample_row = row or {"D": "A Weekend in Lisbon"}
    sample_photo = photo or {"url": "https://images.unsplash.com/demo"}
    sample_article = article_html or "<h2>Lisbon</h2><p>A sample travel article.</p>"
    # Le nom original de l'article reste le titre du brouillon.
    title = sample_row.get("D") or sample_row.get("Article title")
    # La réponse Blogger donne l'identifiant nécessaire à la récupération de l'URL.
    return create_draft(title, sample_photo, sample_article, mock=mock)
