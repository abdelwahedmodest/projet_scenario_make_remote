"""Client HTTP Blogger utilisant le jeton OAuth partagé du pipeline."""
import argparse
import json
import logging
import os
import time
from typing import Any
from urllib.parse import quote

import requests

LOGGER = logging.getLogger(__name__)
RETRYABLE_STATUS_CODES = {404, 503}
DEFAULT_TIMEOUT = 40
DEFAULT_RETRIES = 2


def _response_detail(response: requests.Response) -> str:
    """Extrait le message Google du JSON sans masquer l'erreur HTTP."""
    try:
        payload = response.json()
    except ValueError:
        payload = None

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            detail = error.get("message") or error.get("status")
        else:
            detail = error or payload.get("error_description")
        if detail:
            return str(detail)
    text = (response.text or "").strip()
    return text[:1000] if text else response.reason or "aucun détail fourni"


def _http_error(response: requests.Response) -> RuntimeError:
    return RuntimeError(
        f"Erreur HTTP {response.status_code} de l'API Blogger : "
        f"{_response_detail(response)}"
    )


def _positive_integer(value: str, name: str, allow_zero: bool = False) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} doit être un entier positif.") from error
    invalid = parsed < 0 if allow_zero else parsed <= 0
    if invalid:
        qualifier = "positif ou nul" if allow_zero else "positif"
        raise ValueError(f"{name} doit être un entier {qualifier}.")
    return parsed


def _get_settings(blog_id: str | None) -> tuple[str, int, int]:
    """Charge et valide les paramètres Blogger du profil courant."""
    from modules.common import setting

    selected_blog = str(blog_id or setting("BLOGGER_BLOG_ID")).strip()
    if not selected_blog:
        raise ValueError("BLOGGER_BLOG_ID ne peut pas être vide.")
    timeout = _positive_integer(
        setting("BLOGGER_HTTP_TIMEOUT", str(DEFAULT_TIMEOUT)),
        "BLOGGER_HTTP_TIMEOUT",
    )
    retries = _positive_integer(
        setting("BLOGGER_HTTP_RETRIES", str(DEFAULT_RETRIES)),
        "BLOGGER_HTTP_RETRIES",
        allow_zero=True,
    )
    return selected_blog, timeout, retries


def get_published_url(
    post_id: str,
    blog_id: str | None = None,
    mock: bool = False,
    post_status: str | None = None,
) -> dict[str, Any]:
    """Retourne statut et URL Blogger avec le jeton OAuth Google partagé."""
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
        raw = {"id": resolved_post_id, "url": url, "status": status}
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

    from modules.common import google_credentials

    resolved_blog_id, timeout, retries = _get_settings(blog_id)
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

    credentials = google_credentials(
        allow_service_account=False,
    )
    if not credentials.token:
        raise RuntimeError("Les credentials Google n'ont fourni aucun access token Blogger.")

    endpoint = (
        "https://www.googleapis.com/blogger/v3/blogs/"
        f"{quote(resolved_blog_id, safe='')}/posts/{quote(resolved_post_id, safe='')}"
    )
    response = None
    refreshed = False
    for attempt in range(retries + 1):
        try:
            response = requests.get(
                endpoint,
                headers={"Authorization": f"Bearer {credentials.token}"},
                timeout=timeout,
            )
        except (requests.ConnectionError, requests.Timeout) as error:
            if attempt == retries:
                raise RuntimeError(f"Échec réseau pendant la lecture Blogger : {error}") from error
            time.sleep(0.5 * (2**attempt))
            continue

        if response.status_code == 401 and not refreshed:
            credentials = google_credentials(
                allow_service_account=False,
                force_refresh=True,
            )
            if not credentials.token:
                raise RuntimeError("Le renouvellement OAuth Google n'a fourni aucun access token.")
            refreshed = True
            try:
                response = requests.get(
                    endpoint,
                    headers={"Authorization": f"Bearer {credentials.token}"},
                    timeout=timeout,
                )
            except (requests.ConnectionError, requests.Timeout) as error:
                raise RuntimeError(
                    f"Échec réseau après renouvellement OAuth pendant la lecture Blogger : {error}"
                ) from error

        if response.status_code in RETRYABLE_STATUS_CODES and attempt < retries:
            LOGGER.warning(
                "Blogger GET a répondu HTTP %s (tentative %s/%s); nouvel essai.",
                response.status_code,
                attempt + 1,
                retries + 1,
            )
            time.sleep(0.5 * (2**attempt))
            continue
        break

    if response is None:
        raise RuntimeError("La requête Blogger n'a produit aucune réponse HTTP.")

    try:
        raw = response.json()
    except ValueError:
        raw = None
    if not isinstance(raw, dict):
        raw = None

    if response.status_code == 404:
        error = (
            "Blogger a renvoyé 404 après plusieurs tentatives. Le post peut être "
            "un brouillon, l'ID du blog/post peut être incorrect, ou la propagation "
            f"peut ne pas être terminée. Détail Google : {_response_detail(response)}"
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

    if response.status_code >= 400:
        raise _http_error(response)
    if raw is None:
        raise RuntimeError(
            "La réponse Blogger ne contient pas un objet JSON exploitable."
        )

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
    parser.add_argument("--blog-id", help="ID de blog; sinon BLOGGER_BLOG_ID du profil actif.")
    parser.add_argument("--profile", help="Charger la configuration depuis .env.<profil>.")
    parser.add_argument("--mock", action="store_true", help="Tester sans fichier .env ni appel réseau.")
    args = parser.parse_args()
    if args.profile:
        os.environ["BLOG_PROFILE"] = args.profile
    if not args.post_id:
        parser.error("post_id est requis.")
    result = get_published_url(
        post_id=args.post_id,
        blog_id=args.blog_id,
        mock=args.mock,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
