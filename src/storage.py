"""Persistenz für Zeitreihen (CSV/JSON) und Export für das Web-Dashboard."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .models import NewsItem, PageChange, PriceRecord, RunSummary

PRICE_CSV_FIELDS = [
    "timestamp",
    "tracker_id",
    "name",
    "url",
    "price",
    "target_price",
    "currency",
    "method",
    "is_alert",
    "status",
    "error",
]


def ensure_dirs(*paths: Path) -> None:
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def append_price_records(csv_path: Path, records: list[PriceRecord]) -> list[dict[str, Any]]:
    """Hängt neue Preis-Messpunkte an data/prices.csv an und gibt den Verlauf zurück."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = csv_path.exists() and csv_path.stat().st_size > 0

    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=PRICE_CSV_FIELDS)
        if not file_exists:
            writer.writeheader()
        for rec in records:
            writer.writerow(rec.to_dict())

    return read_price_history(csv_path)


def read_price_history(csv_path: Path) -> list[dict[str, Any]]:
    """Liest die komplette Preis-Historie mit typisierten Zahlenwerten."""
    if not csv_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            row["price"] = float(row["price"]) if row.get("price") not in ("", None, "None") else None
            row["target_price"] = (
                float(row["target_price"]) if row.get("target_price") not in ("", None, "None") else None
            )
            row["is_alert"] = str(row.get("is_alert", "")).lower() == "true"
            rows.append(row)
    return rows


def merge_news_items(news_path: Path, incoming: list[NewsItem], max_history: int = 200) -> list[dict[str, Any]]:
    """Fügt neue News-Einträge dedupliziert an den gespeicherten Verlauf an."""
    existing: list[dict[str, Any]] = load_json(news_path, [])
    by_id: dict[str, dict[str, Any]] = {}

    for item in incoming:
        by_id[item.id] = item.to_dict()

    for old in existing:
        item_id = old.get("id")
        if item_id and item_id not in by_id:
            old_copy = dict(old)
            old_copy["is_new"] = False
            by_id[item_id] = old_copy

    merged = list(by_id.values())
    merged.sort(key=lambda x: x.get("collected_at", ""), reverse=True)
    merged = merged[:max_history]
    save_json(news_path, merged)
    return merged


def append_page_changes(changes_path: Path, changes: list[PageChange], max_history: int = 100) -> list[dict[str, Any]]:
    """Speichert Webseiten-Prüfergebnisse im Verlauf."""
    existing: list[dict[str, Any]] = load_json(changes_path, [])
    combined = [c.to_dict() for c in changes] + existing
    combined = combined[:max_history]
    save_json(changes_path, combined)
    return combined


def build_dashboard_payload(
    config: dict[str, Any],
    summary: RunSummary,
    price_history: list[dict[str, Any]],
    latest_prices: list[PriceRecord],
    news_items: list[dict[str, Any]],
    page_results: list[PageChange],
) -> dict[str, Any]:
    """Erstellt die konsolidierte JSON-Datei für das Web-Dashboard und Apps Script."""
    series_by_tracker: dict[str, list[dict[str, Any]]] = {}
    for row in price_history:
        if row.get("price") is None:
            continue
        tid = row["tracker_id"]
        series_by_tracker.setdefault(tid, []).append(
            {
                "timestamp": row["timestamp"],
                "price": row["price"],
                "target_price": row["target_price"],
                "is_alert": row["is_alert"],
            }
        )

    latest_price_cards: list[dict[str, Any]] = []
    for rec in latest_prices:
        hist = series_by_tracker.get(rec.tracker_id, [])
        prices_only = [p["price"] for p in hist]
        prev_price = prices_only[-2] if len(prices_only) >= 2 else rec.price
        delta = round(rec.price - prev_price, 2) if (rec.price is not None and prev_price is not None) else 0.0
        latest_price_cards.append(
            {
                **rec.to_dict(),
                "min_price": min(prices_only) if prices_only else rec.price,
                "max_price": max(prices_only) if prices_only else rec.price,
                "delta": delta,
                "history": hist[-30:],
            }
        )

    return {
        "project_name": config.get("project_name", "Pro Automation Hub"),
        "timezone": config.get("timezone", "Europe/Vienna"),
        "schedule_hint": config.get("schedule_hint", "Alle 4 Stunden"),
        "summary": summary.to_dict(),
        "prices": latest_price_cards,
        "news": news_items[:60],
        "pages": [p.to_dict() for p in page_results],
    }
