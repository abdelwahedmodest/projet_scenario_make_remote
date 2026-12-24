"""Fonctions partagées pour la configuration, OAuth et les appels Google."""
# Les imports ci-dessous fournissent l'accès aux variables d'environnement et aux fichiers.
import os
import re
import tempfile
from pathlib import Path
from typing import Any

# dotenv charge les paramètres du fichier .env sans remplacer les variables déjà définies.
from dotenv import load_dotenv
# Google Auth gère les jetons OAuth et les comptes de service.
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from google_auth_oauthlib.flow import InstalledAppFlow

# Le chemin racine permet de trouver .env même si le programme est lancé ailleurs.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILE_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
# Les scopes autorisent Sheets, Drive, Docs et l'API Blogger.
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/blogger",
]


def load_profile_environment(profile: str | None = None, *, allow_missing: bool = False) -> Path:
    """Charge le fichier d'environnement du profil actif, ou .env par défaut."""
    selected_profile = profile if profile is not None else os.getenv("BLOG_PROFILE")
    if selected_profile:
        if not PROFILE_NAME_PATTERN.fullmatch(selected_profile):
            raise ValueError(
                "Nom de profil invalide; utilisez uniquement lettres, chiffres, "
                "tirets ou tirets bas."
            )
        env_file = PROJECT_ROOT / f".env.{selected_profile}"
        if not env_file.is_file() and not allow_missing:
            raise FileNotFoundError(
                f"Profil Blogger « {selected_profile} » introuvable : "
                f"le fichier {env_file.name} n'existe pas."
            )
    else:
        env_file = PROJECT_ROOT / ".env"

    load_dotenv(env_file, override=False)
    return env_file


ENV_FILE = load_profile_environment(allow_missing=os.getenv("BLOG_MOCK") == "1")


def setting(name: str, default: str = "") -> str:
    """Renvoie une variable d'environnement et signale les valeurs encore fictives."""
    # La valeur explicite prévaut; les défauts sont réservés aux options documentées.
    value = os.getenv(name, default).strip()
    # Une valeur de type VOTRE_... est un rappel de configuration, pas un secret utilisable.
    if not value or value.startswith("VOTRE_") or value.startswith("A_REMPLIR"):
        raise ValueError(
            f"Configuration manquante ou placeholder pour {name} dans {ENV_FILE.name}"
        )
    # La valeur validée est fournie au module appelant.
    return value


def _save_credentials(token_file: Path, credentials: Credentials) -> None:
    """Enregistre le jeton OAuth atomiquement avec des droits restrictifs."""
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=token_file.parent,
            prefix=f".{token_file.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_file.write(credentials.to_json())
            temporary_path = Path(temporary_file.name)
        os.replace(temporary_path, token_file)
        if os.name != "nt":
            token_file.chmod(0o600)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def google_credentials(
    scopes: list[str] | None = None,
    allow_service_account: bool = True,
    force_refresh: bool = False,
) -> Any:
    """Construit les identifiants Google par compte de service ou OAuth utilisateur."""
    # Les scopes fournis sont copiés pour ne pas modifier la configuration globale.
    requested_scopes = scopes or GOOGLE_SCOPES
    # Le mode service account est utile pour Sheets et Drive si le fichier JSON est renseigné.
    service_path = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
    # Le fichier de compte de service est résolu relativement au projet si nécessaire.
    if allow_service_account and service_path and not service_path.startswith("VOTRE_"):
        credentials_file = Path(service_path)
        if not credentials_file.is_absolute():
            credentials_file = PROJECT_ROOT / credentials_file
        # Le fichier doit exister afin d'éviter une erreur Google peu explicite.
        if not credentials_file.is_file():
            raise FileNotFoundError(f"Fichier de compte de service introuvable : {credentials_file}")
        # Les identifiants sont créés pour les scopes nécessaires.
        return service_account.Credentials.from_service_account_file(
            str(credentials_file), scopes=requested_scopes
        )
    # Le mode OAuth utilisateur est nécessaire notamment pour publier sur Blogger.
    token_file = PROJECT_ROOT / os.getenv("GOOGLE_TOKEN_FILE", "token.json")
    # Les identifiants déjà autorisés sont chargés s'ils sont disponibles.
    try:
        credentials = (
            Credentials.from_authorized_user_file(str(token_file), requested_scopes)
            if token_file.is_file()
            else None
        )
    except (ValueError, KeyError) as error:
        raise RuntimeError(f"Le fichier OAuth {token_file.name} est invalide : {error}") from error

    if force_refresh and (not credentials or not credentials.refresh_token):
        raise RuntimeError(
            "Impossible de renouveler le jeton OAuth Google : token.json ne contient "
            "pas de refresh_token. Réautorisez le compte avec le client OAuth Desktop."
        )
    if credentials and (force_refresh or not credentials.valid) and credentials.refresh_token:
        try:
            credentials.refresh(Request())
        except RefreshError as error:
            raise RuntimeError(
                f"Échec du renouvellement OAuth Google via oauth2.googleapis.com/token : "
                f"{error}"
            ) from error
        if not credentials.valid:
            raise RuntimeError("Google n'a pas fourni de jeton OAuth valide après renouvellement.")
        _save_credentials(token_file, credentials)
    # L'absence de jeton valide lance le flux OAuth local à partir des identifiants client.
    if not credentials or not credentials.valid:
        interactive_setting = os.getenv("GOOGLE_OAUTH_ALLOW_INTERACTIVE", "true").strip().lower()
        if interactive_setting not in {"true", "false"}:
            raise ValueError("GOOGLE_OAUTH_ALLOW_INTERACTIVE doit valoir 'true' ou 'false'.")
        if interactive_setting == "false":
            raise RuntimeError(
                "Identifiants Google absents ou invalides; le flux OAuth interactif est "
                "désactivé. Fournissez un token.json valide ou activez explicitement "
                "GOOGLE_OAUTH_ALLOW_INTERACTIVE=true hors CI."
            )
        client_id = setting("GOOGLE_OAUTH_CLIENT_ID")
        client_secret = setting("GOOGLE_OAUTH_CLIENT_SECRET")
        # La configuration OAuth temporaire est fournie en mémoire au flux d'installation.
        flow = InstalledAppFlow.from_client_config(
            {
                "installed": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": ["http://127.0.0.1"],
                }
            },
            requested_scopes,
        )
        # Le client Desktop utilise une redirection loopback IPv4 sur un port local libre.
        credentials = flow.run_local_server(host="127.0.0.1", port=0, prompt="consent")
        # Le jeton est conservé localement pour les exécutions ultérieures.
        _save_credentials(token_file, credentials)
    # Les identifiants valides sont retournés au client Google demandeur.
    return credentials


def google_api(service_name: str, version: str) -> Any:
    """Construit un client Google API avec les identifiants configurés."""
    # L'import tardif évite de charger la bibliothèque cliente pour les tests simulés.
    from googleapiclient.discovery import build
    # Blogger requiert un compte OAuth utilisateur; les autres APIs acceptent un compte de service.
    credentials = google_credentials(allow_service_account=service_name != "blogger")
    # Le schéma Discovery distant est utilisé car il n'est pas garanti dans l'installation locale.
    return build(
        service_name,
        version,
        credentials=credentials,
        cache_discovery=False,
        static_discovery=False,
    )


def require_text(value: Any, label: str) -> str:
    """Convertit une donnée en texte et refuse explicitement les champs vides."""
    # Les cellules Google Sheets peuvent être nulles ou non textuelles.
    text = "" if value is None else str(value).strip()
    # Les champs requis vides provoquent une erreur lisible avant tout appel distant.
    if not text:
        raise ValueError(f"Le champ obligatoire « {label} » est vide.")
    # Le texte normalisé peut être injecté dans un prompt ou un document.
    return text
