"""Robuster HTTP-Fetcher mit Retry-Logik und Standardbibliothek-Fallback."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass

try:
    import requests  # type: ignore
except ImportError:
    requests = None

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 "
        "ProAutomationHub/1.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-AT,de;q=0.9,en;q=0.8",
}


@dataclass
class FetchResult:
    """Antwort eines HTTP-Abrufs."""

    url: str
    status_code: int
    text: str
    content_type: str = ""


def fetch_url(
    url: str,
    timeout: int = 20,
    retries: int = 2,
    backoff_seconds: float = 1.5,
    headers: dict[str, str] | None = None,
) -> FetchResult:
    """Lädt eine URL mit automatischen Wiederholungsversuchen herunter."""
    merged_headers = {**DEFAULT_HEADERS, **(headers or {})}
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        try:
            if requests is not None:
                resp = requests.get(url, headers=merged_headers, timeout=timeout)
                resp.raise_for_status()
                resp.encoding = resp.encoding or "utf-8"
                return FetchResult(
                    url=resp.url,
                    status_code=resp.status_code,
                    text=resp.text,
                    content_type=resp.headers.get("Content-Type", ""),
                )

            req = urllib.request.Request(url, headers=merged_headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                content_type = resp.headers.get("Content-Type", "")
                charset = resp.headers.get_content_charset() or "utf-8"
                text = raw.decode(charset, errors="replace")
                return FetchResult(
                    url=resp.geturl(),
                    status_code=getattr(resp, "status", 200),
                    text=text,
                    content_type=content_type,
                )
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < retries:
                time.sleep(backoff_seconds * (attempt + 1))

    raise RuntimeError(f"Abruf fehlgeschlagen für {url}: {last_error}") from last_error
