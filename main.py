"""Orchestrateur CLI du scénario complet automate_travel_blogger."""
# argparse fournit une interface CLI pour exécuter le pipeline ou un seul module.
import argparse
# importlib charge les modules numérotés dont les noms commencent par des chiffres.
import importlib
# logging affiche une progression uniforme et des erreurs lisibles.
import logging
# os transmet le profil choisi aux modules chargés dynamiquement.
import os
# sys permet de retourner un code d'échec au shell.
import sys

from plagiarism_checker import record_published_article, verify_article_uniqueness

# Les journaux sont configurés une fois, avec heure, niveau et message.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
# Le logger du pipeline évite les sorties brutes dispersées.
LOGGER = logging.getLogger("travel_blogger")
# L'ordre reprend le graphe du blueprint, y compris le document Docs avant Blogger.
MODULES = {
    "1": "modules.01_filter_sheets_rows",
    "2": "modules.02_generate_article_gemini",
    "3": "modules.03_get_unsplash_photo",
    "4": "modules.04_create_google_doc",
    "5": "modules.05_create_blogger_draft",
    "6": "modules.06_get_blogger_post",
    "7": "modules.07_update_sheets_row",
}


def run_pipeline(mock: bool = False) -> dict:
    """Exécute le pipeline et retourne les identifiants et résultats utiles."""
    # La première étape sélectionne une ligne admissible avec un numéro physique.
    row = importlib.import_module(MODULES["1"]).run(mock=mock)
    # L'absence de données est normale et arrête le pipeline sans créer de ressources.
    if not row:
        LOGGER.info("Aucune ligne Articles ne satisfait les filtres; aucune action effectuée.")
        return {"status": "no_rows"}
    from modules.common import setting

    blog_id = setting("BLOGGER_BLOG_ID")
    # La progression indique le titre ciblé sans afficher les credentials.
    LOGGER.info("Traitement de l'article : %s", row.get("D", ""))
    # Gemini rédige l'article anglais à partir des champs source.
    article = importlib.import_module(MODULES["2"]).run(row=row, mock=mock)
    # La vérification a lieu avant la création de ressources ou tout envoi à Blogger.
    plagiarism_check = verify_article_uniqueness(article)
    plagiarism_flagged = not plagiarism_check["is_unique"]
    if plagiarism_flagged:
        LOGGER.warning(
            "Publication automatique bloquée : similarité maximale %.3f; "
            "l'article sera enregistré comme brouillon pour vérification.",
            plagiarism_check["similarity_score"],
        )
        for flagged_segment in plagiarism_check["flagged_segments"]:
            LOGGER.warning(
                "Passage similaire (%.3f) — source %s : %s",
                flagged_segment["similarity_score"],
                flagged_segment["source"],
                flagged_segment["segment"],
            )
    # Unsplash fournit une photo paysage de la destination.
    photo = importlib.import_module(MODULES["3"]).run(row=row, mock=mock)
    # Drive crée le document d'archive HTML dans le dossier configuré.
    document = importlib.import_module(MODULES["4"]).run(
        row=row, photo=photo, article_html=article, mock=mock
    )
    blogger_module = importlib.import_module(MODULES["5"])
    if plagiarism_flagged:
        post = blogger_module.create_post(
            title=row.get("D") or row.get("Article title"),
            photo=photo,
            article_html=article,
            status="DRAFT",
            mock=mock,
        )
    else:
        # Blogger publie en direct par défaut; BLOGGER_POST_STATUS peut garder un brouillon.
        post = blogger_module.run(row=row, photo=photo, article_html=article, mock=mock)
    # L'adaptateur 6 appelle le client HTTP autonome et son .env dédié.
    blogger_post = importlib.import_module(MODULES["6"]).run(
        post_id=post["id"],
        post_status=post.get("status"),
        blog_id=blog_id,
        mock=mock,
    )
    blogger_status = blogger_post.get("blogger_status") or blogger_post.get("status") or "UNKNOWN"
    published_url = blogger_post.get("published_url") or blogger_post.get("publishedURL")
    if plagiarism_flagged:
        sheet_status = "Plagiat à vérifier"
        pipeline_status = "plagiarism_review"
    elif published_url:
        sheet_status = "Publié"
        pipeline_status = "success"
    elif blogger_status == "DRAFT":
        sheet_status = "Brouillon"
        pipeline_status = "success"
    else:
        sheet_status = "Publication en attente"
        pipeline_status = "pending"
    if published_url and not mock and not plagiarism_flagged:
        record_published_article(
            article_text=article,
            title=row.get("D") or row.get("Article title"),
            source=published_url,
        )
    # La colonne G est actualisée uniquement lorsque Blogger confirme une URL publique.
    update = importlib.import_module(MODULES["7"]).run(
        row=row,
        published_url=None if plagiarism_flagged else published_url,
        status=sheet_status,
        plagiarism_status="À vérifier" if plagiarism_flagged else "",
        mock=mock,
    )
    # La synthèse des réponses permet de vérifier les ressources générées.
    result = {
        "status": pipeline_status,
        "row_number": row["__ROW_NUMBER__"],
        "document_id": document.get("id"),
        "post_id": post["id"],
        "blogger_status": blogger_status,
        "blogger_lookup_status": blogger_post.get("lookup_status", "OK"),
        "published_url": published_url,
        "blogger_error": blogger_post.get("error"),
        "sheet_update": update,
        "similarity_score": plagiarism_check["similarity_score"],
        "flagged_segments": plagiarism_check["flagged_segments"],
    }
    # La fin du pipeline est explicitement consignée.
    LOGGER.info(
        "Pipeline terminé; état du post Blogger %s : %s",
        blogger_status,
        post["id"],
    )
    # Les résultats sont fournis à l'appelant CLI ou à un programme externe.
    return result


def run_one_module(module_name: str, mock: bool = False) -> object:
    """Exécute un module individuel avec des données d'exemple."""
    # L'argument peut être un chiffre ou un nom de fichier lisible.
    normalized = module_name.strip().lower().replace(".py", "")
    # Le nom abrégé/slug est résolu par la table des modules numérotés.
    aliases = {
        "filter": "1", "filter_sheets_rows": "1", "01_filter_sheets_rows": "1",
        "gemini": "2", "generate_article_gemini": "2", "02_generate_article_gemini": "2",
        "unsplash": "3", "get_unsplash_photo": "3", "03_get_unsplash_photo": "3",
        "google_doc": "4", "create_google_doc": "4", "04_create_google_doc": "4",
        "blogger_draft": "5", "create_blogger_draft": "5", "05_create_blogger_draft": "5",
        "blogger_post": "6", "get_blogger_post": "6", "06_get_blogger_post": "6",
        "update_sheets": "7", "update_sheets_row": "7", "07_update_sheets_row": "7",
    }
    # Le nom exact ou son alias doit correspondre à un des sept modules.
    if normalized.isdigit():
        normalized = str(int(normalized))
    number = normalized if normalized in MODULES else aliases.get(normalized)
    if number is None:
        raise ValueError(f"Module inconnu « {module_name} ». Choix : {', '.join(MODULES)}.")
    # L'import dynamique autorise les noms de fichier numérotés.
    module = importlib.import_module(MODULES[number])
    # Les données d'exemple sont créées par chaque module pour permettre son test indépendant.
    output = module.run(mock=mock)
    # Le résultat est consigné pour le diagnostic depuis la ligne de commande.
    LOGGER.info("Résultat du module %s : %s", number, output)
    # La valeur retournée reste disponible si la fonction est utilisée comme bibliothèque.
    return output


def main() -> int:
    """Analyse les arguments et exécute le pipeline complet ou un module isolé."""
    # Le parser définit les commandes et options documentées dans le README.
    parser = argparse.ArgumentParser(description="Automatisation du scénario travel blogger.")
    parser.add_argument("--module", help="Exécuter un module seul (numéro 1-7 ou nom).")
    parser.add_argument("--mock", action="store_true", help="Utiliser des données simulées sans appels réseau.")
    parser.add_argument("--json", action="store_true", help="Afficher le résultat final en JSON.")
    parser.add_argument(
        "--profile",
        help="Charger la configuration du profil depuis .env.<profil>.",
    )
    # Les options sont extraites de la ligne de commande.
    args = parser.parse_args()
    if args.profile:
        os.environ["BLOG_PROFILE"] = args.profile
    try:
        # Un module individuel s'exécute sans lancer les autres étapes du pipeline.
        if args.module:
            result = run_one_module(args.module, mock=args.mock)
        else:
            # Sans --module, le pipeline complet est exécuté dans l'ordre Make.
            result = run_pipeline(mock=args.mock)
        # Le mode JSON donne une sortie structurée aisément réutilisable.
        if args.json:
            import json
            print(json.dumps(result, ensure_ascii=False, indent=2))
        # Un code nul indique que le module ou le pipeline s'est terminé sans exception.
        return 0
    # Les exceptions sont journalisées avec leur trace et le processus renvoie un code d'échec.
    except Exception:
        LOGGER.exception("Échec du scénario.")
        return 1


# L'exécution directe du fichier démarre le CLI et transmet son code au système.
if __name__ == "__main__":
    sys.exit(main())
