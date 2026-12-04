"""Module 4 : crée un document Google Drive depuis le contenu du scénario."""
# html.escape protège les attributs du titre et la légende de la photo.
from html import escape
# Les fonctions communes fournissent l'API Drive/Docs et les paramètres.
from modules.common import google_api, require_text, setting

# L'image du séparateur est la ressource fixe de référence présente dans le blueprint.
SEPARATOR_IMAGE_URL = (
    "https://blogger.googleusercontent.com/img/b/R29vZ2xl/AVvXsEgfaG3cdd9rWiKNwJqJyBufyAju-Pav2QN48rw61Hr9P_U_XGFu1gh4hzxNmjXXsf_mUYFnaPBE7_mZxuIqj4DmLJVu_6GZnYm6R4imMUTDAzhmDIjqXE1aPQ4y8H6hxYugaefwAqcyjqjb0I2Ap_Ksgd45Hm0dmhHnYOqP5ztL5d5_4VGQoPtVEcoGpVw/s1600/ME.png"
)


def build_document_html(title: str, photo: dict, article_html: str) -> str:
    """Assemble le séparateur, la photo Unsplash et l'article en HTML."""
    # Les champs textuels requis sont vérifiés avant de produire le document.
    title = require_text(title, "Article title")
    photo_url = require_text(photo.get("url"), "URL Unsplash")
    article_html = require_text(article_html, "Article HTML")
    # Le contenu reproduit le séparateur du blueprint et utilise la photo récupérée.
    credit = escape(photo.get("credit", "Photo Unsplash"))
    photographer_url = escape(photo.get("photographer_url", ""), quote=True)
    attribution = (
        f'<p><a href="{photographer_url}">{credit}</a></p>'
        if photographer_url
        else f"<p>{credit}</p>"
    )
    return (
        '<div class="separator" style="clear: both;">'
        f'<a href="{SEPARATOR_IMAGE_URL}" style="display:block;padding:1em 0;text-align:center;">'
        f'<img alt="{escape(title, quote=True)}" src="{escape(photo_url, quote=True)}" '
        'style="max-width:100%;height:auto;" /></a></div><p>&nbsp;</p>'
        f"{attribution}<article class=\"travel-blog-post\">{article_html}</article>"
    )


def create_document(title: str, photo: dict, article_html: str, mock: bool = False) -> dict:
    """Crée un Google Doc dans le dossier cible via import HTML Google Drive."""
    # Le HTML est construit une fois pour garder le document fidèle aux entrées.
    content = build_document_html(title, photo, article_html)
    # Le mode simulé vérifie l'assemblage sans créer de fichier distant.
    if mock:
        return {"id": "mock-google-doc-id", "name": title, "content": content}
    # Les identifiants fixes par défaut correspondent au scénario Make fourni.
    folder_id = setting("GOOGLE_DRIVE_FOLDER_ID", "10h6wxp52QjoMFJe0tGfc1h5l9G_R2iOz")
    # L'API Drive convertit le média HTML importé en document Google Docs.
    from googleapiclient.http import MediaIoBaseUpload
    import io
    drive = google_api("drive", "v3")
    # Le contenu UTF-8 est fourni au média avec son type HTML pour la conversion.
    media = MediaIoBaseUpload(io.BytesIO(content.encode("utf-8")), mimetype="text/html", resumable=False)
    # La création place le document au bon endroit et reprend le titre de la ligne.
    document = drive.files().create(
        body={"name": title, "mimeType": "application/vnd.google-apps.document", "parents": [folder_id]},
        media_body=media,
        fields="id,name,webViewLink",
    ).execute()
    # Une réponse incomplète est signalée plutôt que traitée comme une réussite.
    if not document.get("id"):
        raise RuntimeError(f"Google Drive n'a pas renvoyé l'identifiant du document : {document}")
    # L'identifiant et le lien sont retournés pour les logs et la vérification.
    return document


def run(row: dict | None = None, photo: dict | None = None, article_html: str | None = None, mock: bool = False) -> dict:
    """Point d'entrée du module avec jeu de données autonome."""
    # Les données minimales rendent possible un test isolé.
    sample_row = row or {"D": "A Weekend in Lisbon"}
    sample_photo = photo or {"url": "https://images.unsplash.com/demo", "credit": "Unsplash"}
    sample_article = article_html or "<h2>Lisbon</h2><p>A sample travel article.</p>"
    # Le document utilise le titre source de la colonne D.
    title = sample_row.get("D") or sample_row.get("Article title")
    # Le résultat comprend l'identifiant Docs ou son équivalent simulé.
    return create_document(title, sample_photo, sample_article, mock=mock)
