"""Module 1 : sélectionne la première ligne admissible de l'onglet Articles."""
# Les imports donnent accès aux paramètres et au client Sheets partagés.
from modules.common import google_api, setting


def filter_rows(mock: bool = False) -> dict:
    """Retourne la première ligne A:H conforme aux filtres du blueprint."""
    # Le mode simulé fournit une ligne déterministe et ne contacte pas Google.
    if mock:
        return {
            "A": "Europe", "B": "Lisbon", "C": "Slow travel", "D": "A Weekend in Lisbon",
            "E": "A relaxed weekend itinerary", "F": "", "G": "", "H": "non",
            "__ROW_NUMBER__": 2,
        }
    # Les valeurs par défaut reprennent le tableur et l'onglet du scénario.
    spreadsheet_id = setting("GOOGLE_SHEETS_ID", "1b6nBNpwBkSod-cgCm4ibDtKx6n33V80oqw9xP5DJsNM")
    sheet_name = setting("GOOGLE_SHEET_NAME", "Articles")
    # Le client utilise l'API Google Sheets v4.
    sheets = google_api("sheets", "v4")
    # La lecture couvre exactement les colonnes A à H, avec en-têtes en ligne 1.
    response = sheets.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range=f"'{sheet_name}'!A:H",
        valueRenderOption="FORMATTED_VALUE",
    ).execute()
    # Les données vides sont ramenées à une liste pour simplifier le parcours.
    rows = response.get("values", [])
    # On ignore la ligne d'en-tête et conserve naturellement l'ordre croissant des lignes.
    for row_number, values in enumerate(rows[1:], start=2):
        # Les cellules absentes en fin de ligne sont complétées par une chaîne vide.
        padded = (values + [""] * 8)[:8]
        # Le titre est la colonne D et doit être renseigné.
        has_title = bool(str(padded[3]).strip())
        # Le statut F doit être vide et le drapeau H doit être différent de « oui ».
        status_is_empty = not str(padded[5]).strip()
        facebook_not_shared = str(padded[7]).strip().casefold() != "oui"
        # La première ligne valide respecte la limite 1 et l'ordre croissant du blueprint.
        if has_title and status_is_empty and facebook_not_shared:
            # Les valeurs sont exposées par lettre de colonne comme dans le module Make.
            result = {chr(ord("A") + index): padded[index] for index in range(8)}
            # Le numéro physique de ligne est indispensable au module de mise à jour.
            result["__ROW_NUMBER__"] = row_number
            # Une seule ligne est retournée conformément à la limite du scénario.
            return result
    # L'absence de ligne admissible est une condition normale, représentée sans erreur.
    return {}


def run(mock: bool = False) -> dict:
    """Point d'entrée utilisé par l'orchestrateur."""
    # Le point d'entrée explicite garde le nom de fonction commun à tous les modules.
    return filter_rows(mock=mock)
