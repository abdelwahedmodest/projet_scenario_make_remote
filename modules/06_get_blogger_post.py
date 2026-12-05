"""Pipeline adapter for the standalone Blogger HTTP client."""
from modules.http_blogger_published_url import get_published_url


def get_post(
    post_id: str,
    mock: bool = False,
    post_status: str | None = None,
    blog_id: str | None = None,
    env_path: str | None = None,
) -> dict:
    """Compatibility entry point delegating to the isolated HTTP module."""
    return get_published_url(
        post_id=post_id,
        blog_id=blog_id,
        env_path=env_path,
        mock=mock,
        post_status=post_status,
    )


def run(
    post_id: str | None = None,
    mock: bool = False,
    post_status: str | None = None,
    blog_id: str | None = None,
    env_path: str | None = None,
) -> dict:
    """Pipeline entry point; uses the dedicated HTTP Blogger configuration."""
    return get_post(
        post_id=post_id or "mock-blogger-post-id",
        mock=mock,
        post_status=post_status,
        blog_id=blog_id,
        env_path=env_path,
    )
