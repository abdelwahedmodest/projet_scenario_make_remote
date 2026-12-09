"""Standalone OAuth2 client for reading Blogger post status and URL."""
import argparse
import getpass
import json
import logging
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import requests
from dotenv import dotenv_values

LOGGER = logging.getLogger(__name__)
DEFAULT_ENV_PATH = Path(__file__).with_name(".env.http_blogger")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILE_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
RETRYABLE_STATUS_CODES = {404, 503}
MAX_GET_ATTEMPTS = 3


def _resolve_env_path(env_path: str | Path | None) -> Path:
    if env_path:
        return Path(env_path).expanduser()

    profile = os.getenv("BLOG_PROFILE", "").strip()
    if profile:
        if not PROFILE_NAME_PATTERN.fullmatch(profile):
            raise ValueError("Nom de profil BLOG_PROFILE invalide.")
        path = PROJECT_ROOT / f".env.{profile}"
        if not path.is_file():
            raise FileNotFoundError(
                f"Profil Blogger « {profile} » introuvable : "
                f"le fichier {path.name} n'existe pas."
            )
        return path
    return DEFAULT_ENV_PATH


def _read_config(env_path: str | Path | None) -> dict[str, Any]:
    """Load the selected profile, with the legacy HTTP file as shared fallback."""
    path = _resolve_env_path(env_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Fichier de configuration HTTP Blogger introuvable : {path}. "
            "Copiez modules/.env.http_blogger.example vers modules/.env.http_blogger."
        )
    config = {}
    if env_path is None and os.getenv("BLOG_PROFILE", "").strip() and DEFAULT_ENV_PATH.is_file():
        config.update(dotenv_values(DEFAULT_ENV_PATH, interpolate=False))
    for key, value in dotenv_values(path, interpolate=False).items():
        if value is not None and not str(value).strip().startswith("VOTRE_"):
            config[key] = value
        else:
            config.setdefault(key, value)
    return config


def _required(config: dict[str, Any], key: str) -> str:
    value = str(config.get(key) or "").strip()
    if not value or value.startswith("VOTRE_"):
        raise ValueError(f"Configuration manquante ou placeholder pour {key}.")
    return value


def _optional(config: dict[str, Any], key: str) -> str | None:
    value = str(config.get(key) or "").strip()
    if not value or value.startswith("VOTRE_"):
        return None
    return value


def _write_env_values(
    config: dict[str, Any],
    env_path: str | Path | None,
    updates: dict[str, str],
) -> None:
    """Update token variables while preserving the dedicated dotenv file."""
    path = _resolve_env_path(env_path)
    content = path.read_text(encoding="utf-8")
    updated_lines = []
    written = set()
    for line in content.splitlines():
        candidate = line.strip()
        if candidate.startswith("#"):
            candidate = candidate[1:].strip()
        key = candidate.split("=", 1)[0].strip() if "=" in candidate else ""
        if key in updates:
            if key not in written:
                updated_lines.append(f"{key}={json.dumps(updates[key])}")
                written.add(key)
            continue
        updated_lines.append(line)
    for key, value in updates.items():
        if key not in written:
            updated_lines.append(f"{key}={json.dumps(value)}")

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_file.write("\n".join(updated_lines) + "\n")
            temporary_path = Path(temporary_file.name)
        os.replace(temporary_path, path)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()
    config.update(updates)


def build_authorization_url(env_path: str | Path | None = None) -> str:
    """Build the Google OAuth consent URL for an offline refresh-token grant."""
    config = _read_config(env_path)
    authorize_uri = _required(config, "HTTP_BLOGGER_AUTH_URI")
    params = {
        "client_id": _required(config, "HTTP_BLOGGER_CLIENT_ID"),
        "redirect_uri": _required(config, "HTTP_BLOGGER_REDIRECT_URI"),
        "response_type": "code",
        "scope": _required(config, "HTTP_BLOGGER_SCOPE"),
        "access_type": "offline",
        "prompt": "consent",
    }
    separator = "&" if "?" in authorize_uri else "?"
    return f"{authorize_uri}{separator}{urlencode(params)}"


def exchange_authorization_code(
    code: str | None = None,
    env_path: str | Path | None = None,
) -> dict[str, Any]:
    """Exchange an OAuth authorization code and store returned tokens locally."""
    config = _read_config(env_path)
    authorization_code = str(code or _optional(config, "HTTP_BLOGGER_AUTH_CODE") or "").strip()
    if not authorization_code:
        raise ValueError(
            "Code OAuth manquant. Lancez `python modules/http_blogger_published_url.py --auth-url`, "
            "autorisez l'accès, puis relancez avec `--exchange-code` et saisissez le paramètre "
            "`code` reçu sur le redirect URI."
        )
    timeout = int(_required(config, "HTTP_BLOGGER_TIMEOUT"))
    client_id = _required(config, "HTTP_BLOGGER_CLIENT_ID")
    client_secret = _required(config, "HTTP_BLOGGER_CLIENT_SECRET")
    token_uri = _required(config, "HTTP_BLOGGER_TOKEN_URI")
    redirect_uri = _required(config, "HTTP_BLOGGER_REDIRECT_URI")
    response = requests.post(
        token_uri,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": authorization_code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    try:
        token_data = response.json()
    except ValueError as error:
        raise RuntimeError("Le point d'accès OAuth n'a pas renvoyé un JSON valide.") from error
    access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
    if not access_token:
        raise RuntimeError("La réponse OAuth ne contient pas de access_token.")

    updates = {
        "HTTP_BLOGGER_ACCESS_TOKEN": str(access_token),
        "HTTP_BLOGGER_AUTH_CODE": "",
    }
    refresh_token = token_data.get("refresh_token")
    if refresh_token:
        updates["HTTP_BLOGGER_REFRESH_TOKEN"] = str(refresh_token)
    _write_env_values(config, env_path, updates)
    refresh_token_available = bool(
        updates.get("HTTP_BLOGGER_REFRESH_TOKEN")
        or _optional(config, "HTTP_BLOGGER_REFRESH_TOKEN")
    )
    if not refresh_token_available:
        LOGGER.warning(
            "Google n'a pas renvoyé de refresh_token. Vérifiez access_type=offline, "
            "prompt=consent et l'accès existant; réautorisez si nécessaire."
        )
    return {
        "access_token_saved": True,
        "refresh_token_saved": bool(refresh_token),
        "refresh_token_available": refresh_token_available,
        "expires_in": token_data.get("expires_in"),
        "env_path": str(Path(env_path).expanduser() if env_path else DEFAULT_ENV_PATH),
    }


def _refresh_access_token(
    config: dict[str, Any],
    timeout: int,
    env_path: str | Path | None,
) -> str:
    """Exchange this module's refresh token and persist the new access token."""
    refresh_token = _required(config, "HTTP_BLOGGER_REFRESH_TOKEN")
    token_uri = _required(config, "HTTP_BLOGGER_TOKEN_URI")
    response = requests.post(
        token_uri,
        data={
            "client_id": _required(config, "HTTP_BLOGGER_CLIENT_ID"),
            "client_secret": _required(config, "HTTP_BLOGGER_CLIENT_SECRET"),
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=timeout,
    )
    response.raise_for_status()
    try:
        token_data = response.json()
    except ValueError as error:
        raise RuntimeError("Le point d'accès OAuth n'a pas renvoyé un JSON valide.") from error
    access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
    if not access_token:
        raise RuntimeError("La réponse OAuth ne contient pas de access_token.")
    updates = {"HTTP_BLOGGER_ACCESS_TOKEN": str(access_token)}
    new_refresh_token = token_data.get("refresh_token")
    if new_refresh_token:
        updates["HTTP_BLOGGER_REFRESH_TOKEN"] = str(new_refresh_token)
    _write_env_values(config, env_path, updates)
    return str(access_token)


def _parse_response(response: requests.Response) -> dict[str, Any] | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def get_published_url(
    post_id: str,
    blog_id: str | None = None,
    env_path: str | Path | None = None,
    mock: bool = False,
    post_status: str | None = None,
) -> dict[str, Any]:
    """Return Blogger status and URL using this module's dedicated OAuth config."""
    resolved_post_id = str(post_id or "").strip()
    if not resolved_post_id:
        raise ValueError("post_id ne peut pas être vide.")
    expected_status = str(post_status or "").strip().upper()
    if expected_status and expected_status not in {"LIVE", "PUBLISHED", "DRAFT"}:
        raise ValueError(f"Statut Blogger non pris en charge : {post_status}")

    if mock:
        resolved_blog_id = str(blog_id or "mock-blog-id").strip()
        if not resolved_blog_id:
            raise ValueError("blog_id ne peut pas être vide.")
        status = expected_status or "LIVE"
        url = (
            "https://example.blogspot.com/2026/01/mock-post.html"
            if status in {"LIVE", "PUBLISHED"}
            else None
        )
        raw = {
            "id": resolved_post_id,
            "url": url,
            "status": status,
        }
        return {
            "publishedURL": url,
            "url": url,
            "status": status,
            "post_id": resolved_post_id,
            "blog_id": resolved_blog_id,
            "http_status": 200,
            "lookup_status": "MOCK",
            "raw": raw,
        }

    config = _read_config(env_path)
    resolved_blog_id = str(blog_id or _required(config, "HTTP_BLOGGER_BLOG_ID")).strip()
    if not resolved_blog_id:
        raise ValueError("blog_id ne peut pas être vide.")
    if expected_status == "DRAFT":
        LOGGER.info("Post Blogger %s en brouillon : GET ignoré, aucune URL publique.", resolved_post_id)
        raw = {"id": resolved_post_id, "status": "DRAFT"}
        return {
            "publishedURL": None,
            "url": None,
            "status": "DRAFT",
            "post_id": resolved_post_id,
            "blog_id": resolved_blog_id,
            "http_status": None,
            "lookup_status": "SKIPPED",
            "reason": "draft_not_public",
            "raw": raw,
        }

    timeout_value = _required(config, "HTTP_BLOGGER_TIMEOUT")
    try:
        timeout = int(timeout_value)
    except ValueError as error:
        raise ValueError("HTTP_BLOGGER_TIMEOUT doit être un entier positif.") from error
    if timeout <= 0:
        raise ValueError("HTTP_BLOGGER_TIMEOUT doit être un entier positif.")

    scope = _required(config, "HTTP_BLOGGER_SCOPE")
    allowed_scopes = {
        "https://www.googleapis.com/auth/blogger.readonly",
        "https://www.googleapis.com/auth/blogger",
    }
    if scope not in allowed_scopes:
        raise ValueError("HTTP_BLOGGER_SCOPE doit être blogger.readonly ou blogger.")
    # These settings document the OAuth connection; refresh-token flow needs only TOKEN_URI.
    _required(config, "HTTP_BLOGGER_AUTH_URI")
    _required(config, "HTTP_BLOGGER_REDIRECT_URI")
    _required(config, "HTTP_BLOGGER_ALLOWED_ORIGIN")

    access_token = _optional(config, "HTTP_BLOGGER_ACCESS_TOKEN")
    refresh_token = _optional(config, "HTTP_BLOGGER_REFRESH_TOKEN")
    authorization_code = _optional(config, "HTTP_BLOGGER_AUTH_CODE")
    code_exchanged = False
    if not access_token and not refresh_token and authorization_code:
        exchange_authorization_code(authorization_code, env_path=env_path)
        config = _read_config(env_path)
        access_token = _optional(config, "HTTP_BLOGGER_ACCESS_TOKEN")
        refresh_token = _optional(config, "HTTP_BLOGGER_REFRESH_TOKEN")
        code_exchanged = True
    if not access_token and not refresh_token:
        raise ValueError(
            "Aucun token OAuth n'est configuré. Renseignez HTTP_BLOGGER_REFRESH_TOKEN, "
            "ou lancez `python modules/http_blogger_published_url.py --auth-url`, "
            "autorisez l'accès, puis `python modules/http_blogger_published_url.py "
            "--exchange-code` pour saisir le code et l'enregistrer dans le .env dédié."
        )
    refreshed = False
    if not access_token:
        access_token = _refresh_access_token(config, timeout, env_path)
        refresh_token = _optional(config, "HTTP_BLOGGER_REFRESH_TOKEN")
        refreshed = True

    endpoint = (
        "https://www.googleapis.com/blogger/v3/blogs/"
        f"{quote(resolved_blog_id, safe='')}/posts/{quote(resolved_post_id, safe='')}"
    )
    response = None
    for attempt in range(MAX_GET_ATTEMPTS):
        try:
            response = requests.get(
                endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=timeout,
            )
        except (requests.ConnectionError, requests.Timeout):
            if attempt == MAX_GET_ATTEMPTS - 1:
                raise
            time.sleep(0.5 * (2 ** attempt))
            continue

        if response.status_code == 401 and not refreshed:
            if refresh_token:
                access_token = _refresh_access_token(config, timeout, env_path)
                refresh_token = _optional(config, "HTTP_BLOGGER_REFRESH_TOKEN")
                refreshed = True
            elif authorization_code and not code_exchanged:
                exchange_authorization_code(authorization_code, env_path=env_path)
                config = _read_config(env_path)
                access_token = _optional(config, "HTTP_BLOGGER_ACCESS_TOKEN")
                refresh_token = _optional(config, "HTTP_BLOGGER_REFRESH_TOKEN")
                code_exchanged = True
                if not access_token:
                    raise RuntimeError("L'échange OAuth n'a pas enregistré de access_token.")
            else:
                raise RuntimeError(
                    "Google a refusé le access_token (HTTP 401) et aucun refresh_token "
                    "ou code OAuth réutilisable n'est disponible. Lancez --auth-url puis "
                    "--exchange-code pour réautoriser le module."
                )
            response = requests.get(
                endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=timeout,
            )
        if response.status_code in RETRYABLE_STATUS_CODES:
            if attempt < MAX_GET_ATTEMPTS - 1:
                LOGGER.warning(
                    "Blogger GET a répondu HTTP %s (tentative %s/%s); nouvel essai.",
                    response.status_code,
                    attempt + 1,
                    MAX_GET_ATTEMPTS,
                )
                time.sleep(0.5 * (2 ** attempt))
                continue
        break

    if response is None:
        raise RuntimeError("La requête Blogger n'a produit aucune réponse HTTP.")
    raw = _parse_response(response)
    if response.status_code == 404:
        error = (
            "Blogger a renvoyé 404 après plusieurs tentatives. Le post peut être "
            "un brouillon, l'ID du blog/post peut être incorrect, ou la propagation "
            "peut ne pas être terminée."
        )
        LOGGER.warning(error)
        return {
            "publishedURL": None,
            "url": None,
            "status": "UNKNOWN",
            "post_id": resolved_post_id,
            "blog_id": resolved_blog_id,
            "http_status": response.status_code,
            "lookup_status": "PENDING",
            "error": error,
            "raw": raw,
        }

    if response.status_code == 401:
        raise RuntimeError(
            "Google a encore renvoyé HTTP 401 après le renouvellement OAuth. "
            "Vérifiez le scope Blogger et autorisez le bon compte Google."
        )
    response.raise_for_status()
    if raw is None:
        raise RuntimeError("La réponse Blogger ne contient pas un objet JSON exploitable.")

    raw_url = raw.get("url")
    url = str(raw_url).strip() if raw_url is not None else ""
    status_value = raw.get("status")
    status = str(status_value).strip().upper() if status_value else "UNKNOWN"
    published_url = url or None
    error = None
    if status == "DRAFT" and not published_url:
        LOGGER.info("Le post Blogger %s est un brouillon sans URL publique.", resolved_post_id)
    elif status == "UNKNOWN":
        error = "La réponse Blogger ne contient pas de statut; vérifiez le résultat avant de publier l'URL."
        LOGGER.warning("%s Post : %s.", error, resolved_post_id)
    elif status in {"LIVE", "PUBLISHED"} and not published_url:
        error = "Blogger indique un post publié mais ne renvoie pas d'URL."
        LOGGER.warning("%s Post : %s.", error, resolved_post_id)

    result = {
        "publishedURL": published_url,
        "url": published_url,
        "status": status,
        "post_id": resolved_post_id,
        "blog_id": resolved_blog_id,
        "http_status": response.status_code,
        "lookup_status": "OK",
        "raw": raw,
    }
    if error:
        result["error"] = error
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Lire le statut et l'URL d'un post Blogger.")
    parser.add_argument("post_id", nargs="?", help="Identifiant du post Blogger.")
    parser.add_argument("--blog-id", help="ID de blog; sinon HTTP_BLOGGER_BLOG_ID du fichier dédié.")
    parser.add_argument("--env-path", help="Chemin du fichier .env propre à ce module.")
    parser.add_argument("--profile", help="Charger la configuration depuis .env.<profil>.")
    parser.add_argument("--mock", action="store_true", help="Tester sans fichier .env ni appel réseau.")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--auth-url",
        action="store_true",
        help="Générer l'URL Google de consentement OAuth offline.",
    )
    actions.add_argument(
        "--exchange-code",
        action="store_true",
        help="Échanger un code OAuth et enregistrer les tokens dans le .env dédié.",
    )
    args = parser.parse_args()
    if args.profile:
        os.environ["BLOG_PROFILE"] = args.profile
    if args.auth_url:
        print(build_authorization_url(args.env_path))
        return 0
    if args.exchange_code:
        config = _read_config(args.env_path)
        authorization_code = _optional(config, "HTTP_BLOGGER_AUTH_CODE")
        if not authorization_code:
            authorization_code = getpass.getpass("Code OAuth reçu dans le redirect URI : ").strip()
        result = exchange_authorization_code(authorization_code, env_path=args.env_path)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if not args.post_id:
        parser.error("post_id est requis sauf avec --auth-url ou --exchange-code.")
    result = get_published_url(
        post_id=args.post_id,
        blog_id=args.blog_id,
        env_path=args.env_path,
        mock=args.mock,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
