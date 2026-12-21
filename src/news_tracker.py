"""News-Tracker für RSS 2.0, Atom-Feeds und Google News Suchabfragen."""

from __future__ import annotations

import hashlib
import html
import re
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Callable

from .fetcher import FetchResult, fetch_url
from .models import NewsItem, utc_now_iso

TAG_RE = re.compile(r"<[^>]+>")


def build_google_news_rss_url(
    query: str,
    language: str = "de",
    country: str = "AT",
) -> str:
    """Erstellt eine Google-News-RSS-URL für beliebige Suchbegriffe."""
    encoded = urllib.parse.quote(query)
    hl = f"{language}-{country}"
    ceid = f"{country}:{language}"
    return f"https://news.google.com/rss/search?q={encoded}&hl={hl}&gl={country}&ceid={ceid}"


def _clean_html_text(raw: str | None) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    cleaned = TAG_RE.sub(" ", unescaped)
    return re.sub(r"\s+", " ", cleaned).strip()


def _item_id(title: str, link: str) -> str:
    key = f"{link.strip()}|{title.strip()}".encode("utf-8")
    return hashlib.sha256(key).hexdigest()[:16]


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[-1].lower()


def parse_feed_xml(
    xml_text: str,
    source_id: str,
    source_name: str,
    keywords: list[str] | None = None,
    max_items: int = 15,
    collected_at: str | None = None,
) -> list[NewsItem]:
    """Parst RSS 2.0 und Atom XML Feeds und filtert optional nach Keywords."""
    ts = collected_at or utc_now_iso()
    root = ET.fromstring(xml_text.strip())
    entries: list[tuple[str, str, str, str]] = []

    root_name = _local_name(root.tag)
    if root_name == "feed":
        # Atom Feed
        for entry in root:
            if _local_name(entry.tag) != "entry":
                continue
            title = ""
            link = ""
            published = ""
            summary = ""
            for child in entry:
                cname = _local_name(child.tag)
                if cname == "title" and child.text:
                    title = _clean_html_text(child.text)
                elif cname == "link":
                    href = child.attrib.get("href", "")
                    rel = child.attrib.get("rel", "alternate")
                    if href and (not link or rel == "alternate"):
                        link = href.strip()
                elif cname in ("published", "updated") and child.text and not published:
                    published = child.text.strip()
                elif cname in ("summary", "content") and child.text and not summary:
                    summary = _clean_html_text(child.text)
            if title:
                entries.append((title, link, published, summary))
    else:
        # RSS 2.0 Feed
        for item in root.iter():
            if _local_name(item.tag) != "item":
                continue
            title = ""
            link = ""
            published = ""
            summary = ""
            for child in item:
                cname = _local_name(child.tag)
                if cname == "title" and child.text:
                    title = _clean_html_text(child.text)
                elif cname == "link" and child.text:
                    link = child.text.strip()
                elif cname in ("pubdate", "date", "published") and child.text and not published:
                    published = child.text.strip()
                elif cname in ("description", "summary") and child.text and not summary:
                    summary = _clean_html_text(child.text)
            if title:
                entries.append((title, link, published, summary))

    kw_list = [k.strip() for k in (keywords or []) if k.strip()]
    results: list[NewsItem] = []

    for title, link, published, summary in entries:
        haystack = f"{title} {summary}".lower()
        matched = [kw for kw in kw_list if kw.lower() in haystack]
        if kw_list and not matched:
            continue

        results.append(
            NewsItem(
                id=_item_id(title, link),
                source_id=source_id,
                source_name=source_name,
                title=title,
                link=link,
                published=published or ts,
                summary=summary[:280],
                matched_keywords=matched,
                collected_at=ts,
                is_new=True,
            )
        )
        if len(results) >= max_items:
            break

    return results


def run_news_trackers(
    trackers: list[dict[str, Any]],
    existing_ids: set[str] | None = None,
    fetcher: Callable[[str], FetchResult] = fetch_url,
) -> tuple[list[NewsItem], list[str]]:
    """Lädt alle konfigurierten News-Quellen und markiert neue Einträge."""
    seen = set(existing_ids or set())
    collected: list[NewsItem] = []
    errors: list[str] = []
    ts = utc_now_iso()

    for tracker in trackers:
        if not tracker.get("enabled", True):
            continue

        source_id = tracker["id"]
        source_name = tracker["name"]
        try:
            if tracker.get("type") == "google_news":
                url = build_google_news_rss_url(
                    query=tracker["query"],
                    language=tracker.get("language", "de"),
                    country=tracker.get("country", "AT"),
                )
            else:
                url = tracker["url"]

            resp = fetcher(url)
            items = parse_feed_xml(
                xml_text=resp.text,
                source_id=source_id,
                source_name=source_name,
                keywords=tracker.get("keywords"),
                max_items=int(tracker.get("max_items", 10)),
                collected_at=ts,
            )
            for item in items:
                item.is_new = item.id not in seen
                seen.add(item.id)
                collected.append(item)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"News-Tracker '{source_name}': {exc}")

    return collected, errors
