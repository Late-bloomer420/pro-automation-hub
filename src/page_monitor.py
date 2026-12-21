"""Webseiten-Monitor zur Erkennung inhaltlicher Änderungen per Hash und Diff."""

from __future__ import annotations

import difflib
import hashlib
import html
import re
from typing import Any, Callable

from .fetcher import FetchResult, fetch_url
from .models import PageChange, utc_now_iso

try:
    from bs4 import BeautifulSoup  # type: ignore
except ImportError:
    BeautifulSoup = None


def extract_normalized_text(raw_html: str, selector: str | None = None) -> str:
    """Extrahiert normalisierten Text ohne Scripts, Styles oder schwankende Whitespaces."""
    if BeautifulSoup is not None:
        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        target = soup.select_one(selector) if selector else soup
        if target is None:
            target = soup
        lines = [line.strip() for line in target.get_text("\n").splitlines()]
        return "\n".join(line for line in lines if line)

    cleaned = re.sub(
        r"<(script|style|noscript)[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = re.sub(r"</(p|div|li|h[1-6]|tr|br|section|article)>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [re.sub(r"\s+", " ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def compute_content_hash(text: str) -> str:
    """Berechnet einen deterministischen SHA-256-Hash über den normalisierten Text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_diff_preview(old_text: str, new_text: str, max_lines: int = 16) -> str:
    """Erstellt eine kompakte Diff-Vorschau für geänderte Textzeilen."""
    diff = list(
        difflib.unified_diff(
            old_text.splitlines(),
            new_text.splitlines(),
            fromfile="vorher",
            tofile="jetzt",
            lineterm="",
            n=1,
        )
    )
    if not diff:
        return ""
    preview = diff[:max_lines]
    if len(diff) > max_lines:
        preview.append(f"... (+{len(diff) - max_lines} weitere Zeilen)")
    return "\n".join(preview)


def run_page_monitors(
    monitors: list[dict[str, Any]],
    previous_state: dict[str, dict[str, str]],
    fetcher: Callable[[str], FetchResult] = fetch_url,
) -> tuple[list[PageChange], dict[str, dict[str, str]]]:
    """Prüft alle aktivierten Webseiten-Monitore gegen den gespeicherten Zustand."""
    ts = utc_now_iso()
    updated_state: dict[str, dict[str, str]] = {k: dict(v) for k, v in previous_state.items()}
    results: list[PageChange] = []

    for monitor in monitors:
        if not monitor.get("enabled", True):
            continue

        mid = monitor["id"]
        name = monitor["name"]
        url = monitor["url"]
        prev = previous_state.get(mid, {})
        prev_hash = prev.get("hash", "")
        prev_text = prev.get("text", "")

        try:
            resp = fetcher(url)
            text = extract_normalized_text(resp.text, selector=monitor.get("selector"))
            new_hash = compute_content_hash(text)
            changed = bool(prev_hash) and new_hash != prev_hash
            diff_preview = build_diff_preview(prev_text, text) if changed else ""

            updated_state[mid] = {
                "hash": new_hash,
                "text": text[:20000],
                "last_checked": ts,
                "name": name,
                "url": url,
            }
            results.append(
                PageChange(
                    timestamp=ts,
                    monitor_id=mid,
                    name=name,
                    url=url,
                    changed=changed,
                    content_hash=new_hash,
                    previous_hash=prev_hash,
                    diff_preview=diff_preview,
                    status="ok",
                )
            )
        except Exception as exc:  # noqa: BLE001
            results.append(
                PageChange(
                    timestamp=ts,
                    monitor_id=mid,
                    name=name,
                    url=url,
                    changed=False,
                    content_hash=prev_hash,
                    previous_hash=prev_hash,
                    status="error",
                    error=str(exc),
                )
            )

    return results, updated_state
