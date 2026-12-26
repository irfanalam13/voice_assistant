"""Safe, allowlisted browser control for IRRU."""

import ipaddress
import shutil
import subprocess
from collections.abc import Callable
from urllib.parse import quote_plus, urlsplit


APPROVED_DOMAINS = {
    "google.com",
    "youtube.com",
    "github.com",
    "facebook.com",
    "wikipedia.org",
    "stackoverflow.com",
    "reddit.com",
    "duckduckgo.com",
    "python.org",
    "mozilla.org",
    "openai.com",
    "chatgpt.com",
}

WEBSITE_ALIASES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "facebook": "https://www.facebook.com",
    "wikipedia": "https://www.wikipedia.org",
    "stackoverflow": "https://stackoverflow.com",
    "reddit": "https://www.reddit.com",
    "duckduckgo": "https://duckduckgo.com",
    "python docs": "https://docs.python.org",
    "mdn": "https://developer.mozilla.org",
    "mozilla": "https://www.mozilla.org",
    "openai": "https://openai.com",
    "chatgpt": "https://chatgpt.com",
}

SEARCH_ENDPOINT = "https://www.google.com/search?q="


def validate_url(url: str) -> str:
    """Validate and normalize an HTTP or HTTPS URL on an approved domain."""

    if not isinstance(url, str) or not url.strip():
        raise ValueError("Please provide a URL.")

    url = url.strip()

    if len(url) > 2048:
        raise ValueError("URL is too long.")

    if any(ord(character) < 32 or ord(character) == 127 for character in url):
        raise ValueError("URL contains invalid control characters.")

    if "\\" in url or any(character.isspace() for character in url):
        raise ValueError("URL contains invalid characters.")

    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise ValueError("URL is malformed.") from error

    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS URLs are allowed.")

    if not parsed.netloc or not hostname:
        raise ValueError("URL must include a valid hostname.")

    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URLs containing credentials are not allowed.")

    if not hostname.isascii():
        raise ValueError("Internationalized domain names are not supported.")

    hostname = hostname.lower().rstrip(".")

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise ValueError("IP-address URLs are not allowed.")

    if port is not None:
        expected_port = 443 if parsed.scheme.lower() == "https" else 80
        if port != expected_port:
            raise ValueError("Custom URL ports are not allowed.")

    approved = any(
        hostname == domain or hostname.endswith("." + domain)
        for domain in APPROVED_DOMAINS
    )

    if not approved:
        raise ValueError(
            f"Website '{hostname}' is not in IRRU's approved website list."
        )

    return url


def _open_url(
    url: str,
    *,
    runner: Callable | None = None,
    opener_path: str | None = None,
) -> dict:
    """Open a validated URL using the system's default browser."""

    executable = opener_path or shutil.which("xdg-open")

    if not executable:
        raise ValueError("xdg-open is not installed.")

    execute = runner or subprocess.run

    try:
        result = execute(
            [executable, url],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError("Browser launch timed out.") from error
    except OSError as error:
        raise ValueError("Could not open the browser.") from error

    if result.returncode != 0:
        raise ValueError("Could not open the requested website.")

    return {
        "url": url,
        "status": "opened",
    }


def open_url(
    url: str,
    *,
    runner: Callable | None = None,
    opener_path: str | None = None,
) -> dict:
    """Validate and open an approved website URL."""

    safe_url = validate_url(url)
    return _open_url(
        safe_url,
        runner=runner,
        opener_path=opener_path,
    )


def open_website(
    website: str,
    *,
    runner: Callable | None = None,
    opener_path: str | None = None,
) -> dict:
    """Open a known website alias or an approved domain."""

    if not isinstance(website, str) or not website.strip():
        raise ValueError("Please specify a website.")

    normalized = " ".join(website.casefold().split())

    url = WEBSITE_ALIASES.get(normalized)

    if url is None:
        candidate = normalized
        if "://" not in candidate:
            candidate = "https://" + candidate
        url = candidate

    return open_url(
        url,
        runner=runner,
        opener_path=opener_path,
    )


def search_web(
    query: str,
    *,
    runner: Callable | None = None,
    opener_path: str | None = None,
) -> dict:
    """Open a Google search for a user-provided query."""

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Please provide something to search for.")

    query = query.strip()

    if len(query) > 500:
        raise ValueError("Search query is too long.")

    if any(ord(character) < 32 or ord(character) == 127 for character in query):
        raise ValueError("Search query contains invalid characters.")

    url = SEARCH_ENDPOINT + quote_plus(query)

    return _open_url(
        url,
        runner=runner,
        opener_path=opener_path,
    )
