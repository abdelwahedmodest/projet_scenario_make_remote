"""Module 7 : met à jour le statut et, si disponible, l'URL dans Google Sheets."""
# Les fonctions communes fournissent l'API Sheets et la validation des paramètres.
from modules.common import google_api, require_text, setting


def _column_name(column_number: int) -> str:
    """Convertit un index de colonne Sheets en lettres A1."""
    column_name = ""
    while column_number:
        column_number, remainder = divmod(column_number - 1, 26)
        column_name = chr(ord("A") + remainder) + column_name
    return column_name


def _ensure_plagiarism_column(values_api, spreadsheet_id: str, sheet_name: str) -> int:
    """Trouve la colonne Plagiat ou ajoute son en-tête après les colonnes existantes."""
    header_response = values_api.get(
        spreadsheetId=spreadsheet_id,
        range=f"'{sheet_name}'!1:1",
        valueRenderOption="FORMATTED_VALUE",
    ).execute()
    headers = header_response.get("values", [[]])
    headers = headers[0] if headers else []
    for column_number, header in enumerate(headers, start=1):
        if str(header).strip().casefold() == "plagiat":
            return column_number

    column_number = len(headers) + 1
    column_name = _column_name(column_number)
    response = values_api.update(
        spreadsheetId=spreadsheet_id,
        range=f"'{sheet_name}'!{column_name}1",
        valueInputOption="USER_ENTERED",
        body={"values": [["Plagiat"]]},
    ).execute()
    if response.get("updatedCells", 0) < 1:
        raise RuntimeError(f"Google Sheets n'a pas confirmé la création de l'en-tête Plagiat : {response}")
    return column_number


def update_row(
    row_number: int,
    published_url: str | None = None,
    status: str = "Brouillon",
    mock: bool = False,
    plagiarism_status: str | None = None,
) -> dict:
    """Met à jour le statut, l'URL publique et, si demandé, la colonne Plagiat."""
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
    if plagiarism_status is not None and not isinstance(plagiarism_status, str):
        raise ValueError("Le statut Plagiat doit être une chaîne de caractères.")
    # Le mode simulé indique les valeurs qui auraient été écrites.
    if mock:
        result = {
            "row": int(row_number),
            "F": status,
            "G": published_url,
            "mock": True,
        }
        if plagiarism_status is not None:
            result["Plagiat"] = plagiarism_status
        return result
    # Les paramètres utilisent les identifiants du scénario comme valeurs par défaut.
    spreadsheet_id = setting("GOOGLE_SHEETS_ID")
    sheet_name = setting("GOOGLE_SHEET_NAME")
    # Un brouillon sans URL publique ne modifie que F et préserve toute valeur existante en G.
    sheets = google_api("sheets", "v4")
    values_api = sheets.spreadsheets().values()
    plagiarism_column = None
    if plagiarism_status is not None:
        plagiarism_column = _ensure_plagiarism_column(
            values_api, spreadsheet_id, sheet_name
        )
    update_range = f"'{sheet_name}'!F{int(row_number)}"
    values = [[status]]
    if published_url is not None:
        update_range += f":G{int(row_number)}"
        values[0].append(published_url)
    # USER_ENTERED reproduit l'option du blueprint et calcule les valeurs saisies comme Sheets.
    response = values_api.update(
        spreadsheetId=spreadsheet_id,
        range=update_range,
        valueInputOption="USER_ENTERED",
        body={"values": values},
    ).execute()
    # Au minimum, Sheets doit confirmer l'écriture du statut.
    if response.get("updatedCells", 0) < 1:
        raise RuntimeError(f"Google Sheets n'a pas confirmé la mise à jour du statut : {response}")
    if plagiarism_column is not None:
        column_name = _column_name(plagiarism_column)
        plagiarism_response = values_api.update(
            spreadsheetId=spreadsheet_id,
            range=f"'{sheet_name}'!{column_name}{int(row_number)}",
            valueInputOption="USER_ENTERED",
            body={"values": [[plagiarism_status]]},
        ).execute()
        if plagiarism_response.get("updatedCells", 0) < 1:
            raise RuntimeError(
                f"Google Sheets n'a pas confirmé la mise à jour de la colonne Plagiat : "
                f"{plagiarism_response}"
            )
        response["plagiarism_column"] = column_name
        response["plagiarism_updated_cells"] = plagiarism_response["updatedCells"]
    # La réponse de l'API confirme la mise à jour réalisée.
    return response


def run(
    row: dict | None = None,
    published_url: str | None = None,
    status: str = "Brouillon",
    mock: bool = False,
    plagiarism_status: str | None = None,
) -> dict:
    """Point d'entrée du module, qui accepte une ligne avec numéro physique."""
    # Un jeu de données indépendant est fourni pour l'utilisation directe du module.
    sample = row or {"__ROW_NUMBER__": 2}
    # L'écriture utilise le numéro de ligne original et n'ajoute une URL que si elle existe.
    return update_row(
        sample.get("__ROW_NUMBER__", 2),
        published_url=published_url,
        status=status,
        plagiarism_status=plagiarism_status,
        mock=mock,
    )
