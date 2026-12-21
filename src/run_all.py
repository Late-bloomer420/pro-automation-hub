"""CLI-Einstiegspunkt für den Pro Automation Hub (Live- und Demo-Modus)."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .fetcher import FetchResult, fetch_url
from .models import NewsItem, PageChange, PriceRecord, RunSummary, utc_now_iso
from .news_tracker import run_news_trackers
from .notifier import build_markdown_digest, dispatch_notifications
from .page_monitor import compute_content_hash, run_page_monitors
from .price_tracker import run_price_trackers
from .storage import (
    append_page_changes,
    append_price_records,
    build_dashboard_payload,
    ensure_dirs,
    load_json,
    merge_news_items,
    read_price_history,
    save_json,
)


def _seed_demo_history(data_dir: Path, config: dict[str, Any]) -> None:
    """Erstellt eine realistische 7-Tage-Verlaufshistorie im Demo-Modus, falls noch leer."""
    csv_path = data_dir / "prices.csv"
    if csv_path.exists() and csv_path.stat().st_size > 0:
        return

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    demo_curves: dict[str, list[float]] = {
        "sony-wh1000xm5": [319.0, 315.0, 309.0, 299.0, 295.0, 289.0],
        "kindle-paperwhite": [159.99, 159.99, 154.0, 149.0, 149.0, 144.99],
        "ssd-2tb-nvme": [162.5, 159.0, 156.0, 152.0, 149.9, 147.0],
    }

    seed_records: list[PriceRecord] = []
    for day_offset in range(6, 0, -1):
        ts = (now - timedelta(days=day_offset)).isoformat()
        idx = 6 - day_offset
        for tracker in config.get("price_trackers", []):
            tid = tracker["id"]
            curve = demo_curves.get(tid, [100.0 + idx * 2])
            price = curve[min(idx, len(curve) - 1)]
            target = float(tracker["target_price"])
            seed_records.append(
                PriceRecord(
                    timestamp=ts,
                    tracker_id=tid,
                    name=tracker["name"],
                    url=tracker["url"],
                    price=price,
                    target_price=target,
                    currency=tracker.get("currency", "EUR"),
                    method="demo:seed",
                    is_alert=price <= target,
                    status="ok",
                )
            )
    append_price_records(csv_path, seed_records)

    pages_state_path = data_dir / "pages_state.json"
    if not pages_state_path.exists():
        save_json(
            pages_state_path,
            {
                "status-releases": {
                    "hash": "initial-demo-hash-v1",
                    "text": "Release v2.3\n- Verbesserte Export-Funktion\n- Bugfixes im Dashboard",
                    "last_checked": (now - timedelta(hours=4)).isoformat(),
                    "name": "Produkt-Changelog & Releases",
                    "url": "https://example.com/changelog",
                },
                "foerderungen-portal": {
                    "hash": compute_content_hash("Aktuelle Förderperiode Q4: Einreichungen bis 31.12. möglich."),
                    "text": "Aktuelle Förderperiode Q4: Einreichungen bis 31.12. möglich.",
                    "last_checked": (now - timedelta(hours=4)).isoformat(),
                    "name": "Förderungen & Fristen",
                    "url": "https://example.com/foerderungen",
                },
            },
        )


def _demo_fetcher(url: str) -> FetchResult:
    """Simuliert realistische HTML- und RSS-Antworten für den Offline-Demo-Lauf."""
    if "sony-wh1000xm5" in url:
        html = """
        <html><head>
          <script type="application/ld+json">
            {"@type":"Product","name":"Sony WH-1000XM5","offers":{"@type":"Offer","price":"269.00","priceCurrency":"EUR"}}
          </script>
        </head><body><span class="product-price">269,00 €</span></body></html>
        """
        return FetchResult(url=url, status_code=200, text=html, content_type="text/html")

    if "kindle-paperwhite" in url:
        html = '<html><body><div data-price="142,99 €">142,99 €</div></body></html>'
        return FetchResult(url=url, status_code=200, text=html, content_type="text/html")

    if "samsung-990-pro-2tb" in url:
        html = '<html><head><meta property="product:price:amount" content="141.90"></head><body><span class="price-current">141,90 €</span></body></html>'
        return FetchResult(url=url, status_code=200, text=html, content_type="text/html")

    if "news.google.com" in url:
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Google News KI</title>
          <item>
            <title>Google Antigravity erweitert Cloud-Agenten für automatisierte Workflows</title>
            <link>https://example.com/news/antigravity-workflows</link>
            <pubDate>Mon, 21 Dec 2026 08:15:00 GMT</pubDate>
            <description>Neue Remote-Agenten verbinden GitHub, Google Sheets und Cloud-Analysen nahtlos.</description>
          </item>
          <item>
            <title>Gemini in Google Apps Script: Schnellere Automatisierung für Gmail und Kalender</title>
            <link>https://example.com/news/apps-script-gemini</link>
            <pubDate>Mon, 21 Dec 2026 07:30:00 GMT</pubDate>
            <description>KI-gestützte Trigger vereinfachen tägliche Berichte und Daten-Synchronisation.</description>
          </item>
          <item>
            <title>Cloud-Preistrends: Worauf Teams bei automatisierten Datenpipelines achten</title>
            <link>https://example.com/news/cloud-pipelines</link>
            <pubDate>Sun, 20 Dec 2026 19:00:00 GMT</pubDate>
            <description>Serverless-Architekturen mit GitHub Actions und Google Cloud sparen laufende Kosten.</description>
          </item>
        </channel></rss>"""
        return FetchResult(url=url, status_code=200, text=rss, content_type="application/xml")

    if "heise.de" in url:
        atom = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"><title>Heise Ticker</title>
          <entry>
            <title>Python 3.13 &amp; KI-Skripte: Schlanke Automatisierung ohne eigene Server</title>
            <link rel="alternate" href="https://example.com/heise/python-serverless"/>
            <updated>2026-12-21T09:00:00Z</updated>
            <summary>Wie sich GitHub Actions und Cloud-Skripte ideal für wiederkehrende Aufgaben kombinieren lassen.</summary>
          </entry>
          <entry>
            <title>Sicherheit im Blick: Best Practices für API-Keys und Webhooks in GitHub</title>
            <link rel="alternate" href="https://example.com/heise/github-secrets"/>
            <updated>2026-12-21T06:45:00Z</updated>
            <summary>Secrets richtig verwalten und Benachrichtigungen sicher an Google Sheets weiterleiten.</summary>
          </entry>
        </feed>"""
        return FetchResult(url=url, status_code=200, text=atom, content_type="application/atom+xml")

    if "changelog" in url:
        html = """<html><body><main>
          <h1>Release v2.4 (NEU)</h1>
          <p>- Neue Preisalarm-Schwellenwerte pro Produkt</p>
          <p>- Direkt-Export nach Google Sheets &amp; Gmail Digest</p>
          <p>- Verbesserte Export-Funktion</p>
        </main></body></html>"""
        return FetchResult(url=url, status_code=200, text=html, content_type="text/html")

    html = "<html><body><article>Aktuelle Förderperiode Q4: Einreichungen bis 31.12. möglich.</article></body></html>"
    return FetchResult(url=url, status_code=200, text=html, content_type="text/html")


def execute_pipeline(
    config_path: Path,
    data_dir: Path,
    docs_dir: Path,
    only: set[str] | None = None,
    demo: bool = False,
    notify: bool = False,
) -> dict[str, Any]:
    """Führt alle ausgewählten Tracker aus, speichert Verläufe und erzeugt das Dashboard-JSON."""
    config = load_json(config_path, {})
    ensure_dirs(data_dir, docs_dir / "data")

    if demo:
        _seed_demo_history(data_dir, config)

    fetcher = _demo_fetcher if demo else fetch_url
    active = only or {"prices", "news", "pages"}
    errors: list[str] = []

    # 1. Preis-Tracker
    latest_prices: list[PriceRecord] = []
    prices_csv = data_dir / "prices.csv"
    if "prices" in active:
        latest_prices = run_price_trackers(config.get("price_trackers", []), fetcher=fetcher)
        price_history = append_price_records(prices_csv, latest_prices)
        for rec in latest_prices:
            if rec.status == "error":
                errors.append(f"Preis-Tracker '{rec.name}': {rec.error}")
    else:
        price_history = read_price_history(prices_csv)

    # 2. News-Tracker
    news_path = data_dir / "news.json"
    existing_news = load_json(news_path, [])
    existing_ids = {item["id"] for item in existing_news if "id" in item}
    new_news_count = 0
    if "news" in active:
        incoming_news, news_errors = run_news_trackers(
            config.get("news_trackers", []),
            existing_ids=existing_ids,
            fetcher=fetcher,
        )
        errors.extend(news_errors)
        new_news_count = sum(1 for item in incoming_news if item.is_new)
        merged_news = merge_news_items(news_path, incoming_news)
    else:
        merged_news = existing_news

    # 3. Webseiten-Monitor
    pages_state_path = data_dir / "pages_state.json"
    changes_path = data_dir / "changes.json"
    page_results: list[PageChange] = []
    if "pages" in active:
        prev_state = load_json(pages_state_path, {})
        page_results, updated_state = run_page_monitors(
            config.get("page_monitors", []),
            previous_state=prev_state,
            fetcher=fetcher,
        )
        save_json(pages_state_path, updated_state)
        append_page_changes(changes_path, page_results)
        for res in page_results:
            if res.status == "error":
                errors.append(f"Web-Monitor '{res.name}': {res.error}")

    # 4. Zusammenfassung & Dashboard-Export
    summary = RunSummary(
        run_at=utc_now_iso(),
        mode="demo" if demo else "live",
        prices_checked=len(latest_prices),
        price_alerts=[p.to_dict() for p in latest_prices if p.is_alert],
        news_new_count=new_news_count,
        news_total_count=len(merged_news),
        pages_checked=len(page_results),
        pages_changed=[p.to_dict() for p in page_results if p.changed],
        errors=errors,
    )

    dashboard = build_dashboard_payload(
        config=config,
        summary=summary,
        price_history=price_history,
        latest_prices=latest_prices,
        news_items=merged_news,
        page_results=page_results,
    )

    save_json(data_dir / "summary.json", summary.to_dict())
    save_json(docs_dir / "data" / "dashboard.json", dashboard)

    digest_md = build_markdown_digest(dashboard)
    (data_dir / "latest_digest.md").write_text(digest_md, encoding="utf-8")

    if notify:
        notif_statuses = dispatch_notifications(config, dashboard)
        dashboard["notification_statuses"] = notif_statuses

    return dashboard


def main() -> None:
    parser = argparse.ArgumentParser(description="Pro Automation Hub – Preis-, News- & Web-Tracker")
    parser.add_argument("--config", type=Path, default=Path("config.json"), help="Pfad zur config.json")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Ordner für Rohdaten & Verlauf")
    parser.add_argument("--docs-dir", type=Path, default=Path("docs"), help="Ordner für das statische Dashboard")
    parser.add_argument(
        "--only",
        type=str,
        default="",
        help="Optional kommagetrennte Module: prices,news,pages",
    )
    parser.add_argument("--demo", action="store_true", help="Führt einen Offline-Demo-Lauf mit Beispieldaten aus")
    parser.add_argument("--notify", action="store_true", help="Sendet Webhooks (Apps Script / Discord), falls gesetzt")

    args = parser.parse_args()
    only_set = {part.strip() for part in args.only.split(",") if part.strip()} or None

    dashboard = execute_pipeline(
        config_path=args.config,
        data_dir=args.data_dir,
        docs_dir=args.docs_dir,
        only=only_set,
        demo=args.demo,
        notify=args.notify,
    )
    print(build_markdown_digest(dashboard))


if __name__ == "__main__":
    main()
