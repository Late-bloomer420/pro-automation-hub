"""Datenmodelle für Preis-Tracker, News-Tracker und Webseiten-Monitor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    """Gibt den aktuellen UTC-Zeitstempel im ISO-8601-Format zurück."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class PriceRecord:
    """Einzelner Preis-Messpunkt für ein überwachtes Produkt."""

    timestamp: str
    tracker_id: str
    name: str
    url: str
    price: float | None
    target_price: float | None
    currency: str = "EUR"
    method: str = ""
    is_alert: bool = False
    status: str = "ok"
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NewsItem:
    """Gesammelter News-Artikel aus RSS, Atom oder Google News."""

    id: str
    source_id: str
    source_name: str
    title: str
    link: str
    published: str
    summary: str = ""
    matched_keywords: list[str] = field(default_factory=list)
    collected_at: str = field(default_factory=utc_now_iso)
    is_new: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PageChange:
    """Ergebnis einer Webseiten-Änderungsprüfung."""

    timestamp: str
    monitor_id: str
    name: str
    url: str
    changed: bool
    content_hash: str
    previous_hash: str = ""
    diff_preview: str = ""
    status: str = "ok"
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunSummary:
    """Zusammenfassung eines kompletten Automations-Durchlaufs."""

    run_at: str
    mode: str
    prices_checked: int
    price_alerts: list[dict[str, Any]]
    news_new_count: int
    news_total_count: int
    pages_checked: int
    pages_changed: list[dict[str, Any]]
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
