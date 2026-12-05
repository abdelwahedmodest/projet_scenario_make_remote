"""Module 7 : met à jour le statut et, si disponible, l'URL dans Google Sheets."""
# Les fonctions communes fournissent l'API Sheets et la validation des paramètres.
from modules.common import google_api, require_text, setting


def update_row(
    row_number: int,
    published_url: str | None = None,
    status: str = "Brouillon",
    mock: bool = False,
) -> dict:
    """Écrit le statut en F et, si fourni, l'URL publique en G."""
    # Le numéro doit être un entier de ligne valide retourné par le filtre.
    if int(row_number) < 2:
        raise ValueError("Le numéro de ligne doit être supérieur ou égal à 2.")
    # Le statut est obligatoire, tandis qu'un brouillon peut ne pas avoir d'URL publique.
    status = require_text(status, "Status")
    # Une URL absente ou vide signifie qu'il ne faut pas écraser la valeur existante en G.
    if published_url is not None and str(published_url).strip():
        published_url = require_text(published_url, "Published URL")
    else:
        published_url = None
    # Le mode simulé indique les valeurs qui auraient été écrites.
    if mock:
        return {
            "row": int(row_number),
            "F": status,
            "G": published_url,
            "mock": True,
        }
    # Les paramètres utilisent les identifiants du scénario comme valeurs par défaut.
    spreadsheet_id = setting("GOOGLE_SHEETS_ID", "1b6nBNpwBkSod-cgCm4ibDtKx6n33V80oqw9xP5DJsNM")
    sheet_name = setting("GOOGLE_SHEET_NAME", "Articles")
    # Un brouillon sans URL publique ne modifie que F et préserve toute valeur existante en G.
    sheets = google_api("sheets", "v4")
    update_range = f"'{sheet_name}'!F{int(row_number)}"
    values = [[status]]
    if published_url is not None:
        update_range += f":G{int(row_number)}"
        values[0].append(published_url)
    # USER_ENTERED reproduit l'option du blueprint et calcule les valeurs saisies comme Sheets.
    response = sheets.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=update_range,
        valueInputOption="USER_ENTERED",
        body={"values": values},
    ).execute()
    # Au minimum, Sheets doit confirmer l'écriture du statut.
    if response.get("updatedCells", 0) < 1:
        raise RuntimeError(f"Google Sheets n'a pas confirmé la mise à jour du statut : {response}")
    # La réponse de l'API confirme la mise à jour réalisée.
    return response


def run(
    row: dict | None = None,
    published_url: str | None = None,
    status: str = "Brouillon",
    mock: bool = False,
) -> dict:
    """Point d'entrée du module, qui accepte une ligne avec numéro physique."""
    # Un jeu de données indépendant est fourni pour l'utilisation directe du module.
    sample = row or {"__ROW_NUMBER__": 2}
    # L'écriture utilise le numéro de ligne original et n'ajoute une URL que si elle existe.
    return update_row(
        sample.get("__ROW_NUMBER__", 2),
        published_url=published_url,
        status=status,
        mock=mock,
    )
