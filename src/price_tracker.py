"""Preis-Tracker mit automatischer Preis-Erkennung (JSON-LD, Meta, CSS, Regex)."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from .fetcher import FetchResult, fetch_url
from .models import PriceRecord, utc_now_iso

try:
    from bs4 import BeautifulSoup  # type: ignore
except ImportError:
    BeautifulSoup = None

JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
META_PRICE_RE = re.compile(
    r'<meta[^>]+(?:property|name|itemprop)=["\']'
    r'(?:product:price:amount|og:price:amount|price)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
META_PRICE_REV_RE = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name|itemprop)=["\']'
    r'(?:product:price:amount|og:price:amount|price)["\']',
    re.IGNORECASE,
)
CURRENCY_PRICE_RE = re.compile(
    r"(?:(?:€|EUR|USD|\$|CHF)\s*([0-9]{1,3}(?:[.,\s][0-9]{3})*(?:[.,][0-9]{2})?|[0-9]+(?:[.,][0-9]{1,2})?))"
    r"|(?:([0-9]{1,3}(?:[.,\s][0-9]{3})*(?:[.,][0-9]{2})?|[0-9]+(?:[.,][0-9]{1,2})?)\s*(?:,-)?\s*(?:€|EUR|USD|\$|CHF))",
    re.IGNORECASE,
)


def parse_price_number(raw: Any) -> float | None:
    """Konvertiert deutsche und internationale Preis-Strings in einen Float-Wert.

    Beispiele:
      '1.299,90 €' -> 1299.90
      '249,- €'    -> 249.0
      '$1,299.50'  -> 1299.50
      '279.00'     -> 279.0
    """
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return round(float(raw), 2) if raw > 0 else None

    text = str(raw).strip()
    if not text:
        return None

    # Entferne Währungssymbole, geschützte Leerzeichen und ',-'
    cleaned = text.replace("\xa0", " ").replace(",-", ".00")
    match = re.search(r"[0-9][0-9.,\s]*[0-9]|[0-9]+", cleaned)
    if not match:
        return None

    num_str = match.group(0).replace(" ", "")

    # Bestimme Dezimaltrennzeichen anhand der letzten Position von '.' und ','
    if "," in num_str and "." in num_str:
        if num_str.rfind(",") > num_str.rfind("."):
            # Deutsches Format: 1.299,90
            num_str = num_str.replace(".", "").replace(",", ".")
        else:
            # Englisches Format: 1,299.90
            num_str = num_str.replace(",", "")
    elif "," in num_str:
        parts = num_str.split(",")
        if len(parts[-1]) in (1, 2):
            num_str = "".join(parts[:-1]) + "." + parts[-1]
        else:
            num_str = num_str.replace(",", "")
    elif "." in num_str:
        parts = num_str.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[-1]) == 3):
            num_str = num_str.replace(".", "")

    try:
        value = round(float(num_str), 2)
        return value if value > 0 else None
    except ValueError:
        return None


def _extract_from_json_ld_obj(obj: Any) -> float | None:
    """Sucht rekursiv nach Preisangaben in schema.org JSON-LD Objekten."""
    if isinstance(obj, list):
        for item in obj:
            found = _extract_from_json_ld_obj(item)
            if found is not None:
                return found
        return None

    if not isinstance(obj, dict):
        return None

    if "offers" in obj:
        found = _extract_from_json_ld_obj(obj["offers"])
        if found is not None:
            return found

    for key in ("price", "lowPrice", "highPrice"):
        if key in obj:
            parsed = parse_price_number(obj[key])
            if parsed is not None:
                return parsed

    if "@graph" in obj:
        return _extract_from_json_ld_obj(obj["@graph"])

    return None


def extract_price_from_html(html: str, selector: str | None = None) -> tuple[float | None, str]:
    """Extrahiert einen Preis aus HTML mit mehrstufiger Strategie.

    Reihenfolge:
    1. CSS-Selektor (falls konfiguriert und BeautifulSoup verfügbar)
    2. Strukturierte Daten (JSON-LD Product/Offer)
    3. OpenGraph / Meta-Tags (product:price:amount)
    4. Währungs-Regex im sichtbaren Text
    """
    # 1. CSS-Selektor via BeautifulSoup
    if selector and BeautifulSoup is not None:
        soup = BeautifulSoup(html, "html.parser")
        el = soup.select_one(selector)
        if el is not None:
            candidate = el.get("content") or el.get("data-price") or el.get_text(" ", strip=True)
            parsed = parse_price_number(candidate)
            if parsed is not None:
                return parsed, f"selector:{selector}"

    # 2. JSON-LD
    for raw_json in JSON_LD_RE.findall(html):
        try:
            data = json.loads(raw_json.strip())
        except json.JSONDecodeError:
            continue
        parsed = _extract_from_json_ld_obj(data)
        if parsed is not None:
            return parsed, "json-ld"

    # 3. Meta-Tags
    for pattern in (META_PRICE_RE, META_PRICE_REV_RE):
        meta_match = pattern.search(html)
        if meta_match:
            parsed = parse_price_number(meta_match.group(1))
            if parsed is not None:
                return parsed, "meta"

    # 4. Regex-Fallback (Script/Style vorher entfernen)
    stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    for match in CURRENCY_PRICE_RE.finditer(stripped):
        raw_val = match.group(1) or match.group(2)
        parsed = parse_price_number(raw_val)
        if parsed is not None:
            return parsed, "regex"

    return None, "not_found"


def check_price_tracker(
    tracker: dict[str, Any],
    fetcher: Callable[[str], FetchResult] = fetch_url,
    timestamp: str | None = None,
) -> PriceRecord:
    """Prüft einen einzelnen konfigurierten Preis-Tracker."""
    ts = timestamp or utc_now_iso()
    target = tracker.get("target_price")
    target_float = float(target) if target is not None else None
    currency = tracker.get("currency", "EUR")

    try:
        resp = fetcher(tracker["url"])
        price, method = extract_price_from_html(resp.text, selector=tracker.get("selector"))
        if price is None:
            return PriceRecord(
                timestamp=ts,
                tracker_id=tracker["id"],
                name=tracker["name"],
                url=tracker["url"],
                price=None,
                target_price=target_float,
                currency=currency,
                method=method,
                is_alert=False,
                status="no_price",
                error="Kein Preis auf der Seite erkannt (Selector/JSON-LD/Regex).",
            )

        is_alert = target_float is not None and price <= target_float
        return PriceRecord(
            timestamp=ts,
            tracker_id=tracker["id"],
            name=tracker["name"],
            url=tracker["url"],
            price=price,
            target_price=target_float,
            currency=currency,
            method=method,
            is_alert=is_alert,
            status="ok",
        )
    except Exception as exc:  # noqa: BLE001
        return PriceRecord(
            timestamp=ts,
            tracker_id=tracker["id"],
            name=tracker["name"],
            url=tracker["url"],
            price=None,
            target_price=target_float,
            currency=currency,
            status="error",
            error=str(exc),
        )


def run_price_trackers(
    trackers: list[dict[str, Any]],
    fetcher: Callable[[str], FetchResult] = fetch_url,
) -> list[PriceRecord]:
    """Führt alle aktivierten Preis-Tracker aus."""
    ts = utc_now_iso()
    records: list[PriceRecord] = []
    for tracker in trackers:
        if not tracker.get("enabled", True):
            continue
        records.append(check_price_tracker(tracker, fetcher=fetcher, timestamp=ts))
    return records
