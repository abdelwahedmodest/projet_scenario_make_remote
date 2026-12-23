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


from modules.article_metadata import is_automaintenance, validate_article


def build_post_body(title: str, photo: dict, article_html: str,
                    description: str, labels: list[str]) -> dict:
    """Construit uniquement les champs pris en charge par Blogger."""
    article = validate_article({
        "title": title, "html": article_html,
        "description": description, "labels": labels,
    }, french=is_automaintenance())
    summary = (
        '<p class="article-summary">'
        + escape(article["description"])
        + "</p>"
    )
    return {
        "title": article["title"],
        "content": build_post_content(
            article["title"], photo, summary + "\n" + article["html"]
        ),
        "labels": article["labels"],
    }


def create_post(
    title: str, photo: dict, article_html: str, status: str = "LIVE",
    mock: bool = False, *, description: str, labels: list[str],
) -> dict:
    """Crée un post avec ses labels et son résumé dans le contenu."""
    status = require_text(status, "Blogger post status").upper()
    if status not in {"LIVE", "DRAFT"}:
        raise ValueError("BLOGGER_POST_STATUS doit être LIVE ou DRAFT.")
    body = build_post_body(title, photo, article_html, description, labels)
    if mock:
        return {"id": "mock-blogger-post-id", "status": status, **body}
    blogger = google_api("blogger", "v3")
    response = blogger.posts().insert(
        blogId=setting("BLOGGER_BLOG_ID"), body=body, isDraft=status == "DRAFT",
    ).execute()
    if not response.get("id"):
        raise RuntimeError("Blogger n'a pas renvoyé l'identifiant du post.")
    response.setdefault("status", status)
    return response


def create_draft(title: str, photo: dict, article_html: str, mock: bool = False,
                 *, description: str, labels: list[str]) -> dict:
    return create_post(title, photo, article_html, status="DRAFT", mock=mock,
                       description=description, labels=labels)


def run(row: dict | None = None, photo: dict | None = None,
        article_html: str | None = None, mock: bool = False, *,
        description: str | None = None, labels: list[str] | None = None) -> dict:
    """Point d'entrée du module, avec données de démonstration en mode mock."""
    if mock and row is None:
        if is_automaintenance():
            row = {"D": "Conseils pour entretenir sa voiture au quotidien"}
            article_html = "<h2>Entretien courant</h2><p>Vérifiez les niveaux de votre voiture.</p>"
            description = "Découvrez les vérifications courantes pour entretenir votre voiture."
            labels = ["entretien automobile", "conseils pratiques", "entretien du véhicule"]
        else:
            row = {"D": "A thoughtful weekend in Lisbon"}
            article_html = "<h2>Lisbon</h2><p>Explore the city on foot.</p>"
            description = "Explore Lisbon on foot with practical ideas for a relaxed weekend."
            labels = ["Lisbon", "travel", "weekend"]
    photo = photo or {"url": "https://images.unsplash.com/demo"}
    title = (row or {}).get("D") or (row or {}).get("Article title")
    status = "LIVE" if mock else setting("BLOGGER_POST_STATUS", "LIVE").upper()
    return create_post(title, photo, article_html or "", status=status, mock=mock,
                       description=description or "", labels=labels or [])
