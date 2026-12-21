"""Automatisierte Tests für Preis-Tracker, News-Tracker, Web-Monitor und Pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.fetcher import FetchResult
from src.news_tracker import build_google_news_rss_url, parse_feed_xml, run_news_trackers
from src.page_monitor import run_page_monitors
from src.price_tracker import check_price_tracker, extract_price_from_html, parse_price_number
from src.run_all import execute_pipeline


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.299,90 €", 1299.9),
        ("249,- €", 249.0),
        ("$1,299.50", 1299.5),
        ("EUR 89,95", 89.95),
        ("279.00", 279.0),
        (145, 145.0),
        ("kein preis", None),
        ("", None),
    ],
)
def test_parse_price_number(raw: object, expected: float | None) -> None:
    assert parse_price_number(raw) == expected


def test_extract_price_strategies() -> None:
    json_ld_html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "offers": {"@type": "Offer", "price": "269.90"}}
      </script>
    </head><body></body></html>
    """
    price, method = extract_price_from_html(json_ld_html)
    assert price == 269.9
    assert method == "json-ld"

    meta_html = '<html><head><meta property="product:price:amount" content="149,50"></head></html>'
    price, method = extract_price_from_html(meta_html)
    assert price == 149.5
    assert method == "meta"

    regex_html = "<html><body><div>Sonderangebot heute: 89,99 € inkl. MwSt.</div></body></html>"
    price, method = extract_price_from_html(regex_html)
    assert price == 89.99
    assert method == "regex"


def test_check_price_tracker_triggers_alert() -> None:
    tracker = {
        "id": "demo-item",
        "name": "Demo Kopfhörer",
        "url": "https://example.com/item",
        "target_price": 250.0,
        "currency": "EUR",
    }

    def fake_fetch(url: str) -> FetchResult:
        return FetchResult(url=url, status_code=200, text="<div>Jetzt nur 229,90 €</div>")

    rec = check_price_tracker(tracker, fetcher=fake_fetch)
    assert rec.status == "ok"
    assert rec.price == 229.9
    assert rec.is_alert is True


def test_news_rss_and_atom_parsing_with_keywords() -> None:
    rss = """<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item>
        <title>Neues Gemini Update für Cloud-Agenten</title>
        <link>https://example.com/a</link>
        <pubDate>Mon, 21 Dec 2026 08:00:00 GMT</pubDate>
        <description>Automatische Workflows leicht gemacht.</description>
      </item>
      <item>
        <title>Fußball Ergebnisse vom Wochenende</title>
        <link>https://example.com/b</link>
        <description>Alle Tore der Liga.</description>
      </item>
    </channel></rss>"""

    items = parse_feed_xml(rss, "src1", "Test RSS", keywords=["Gemini", "Cloud"])
    assert len(items) == 1
    assert items[0].title.startswith("Neues Gemini")
    assert set(items[0].matched_keywords) == {"Gemini", "Cloud"}

    atom = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Python Automatisierung ohne Server</title>
        <link rel="alternate" href="https://example.com/py"/>
        <updated>2026-12-21T09:00:00Z</updated>
        <summary>GitHub Actions im Praxis-Einsatz.</summary>
      </entry>
    </feed>"""
    atom_items = parse_feed_xml(atom, "src2", "Test Atom", keywords=["Python"])
    assert len(atom_items) == 1
    assert atom_items[0].link == "https://example.com/py"

    gnews_url = build_google_news_rss_url("Google AI", language="de", country="AT")
    assert "news.google.com/rss/search" in gnews_url
    assert "Google%20AI" in gnews_url


def test_news_deduplication() -> None:
    rss = """<rss version="2.0"><channel>
      <item><title>KI-News 1</title><link>https://example.com/1</link></item>
    </channel></rss>"""
    trackers = [{"id": "t1", "name": "Feed", "type": "rss", "url": "https://example.com/rss", "keywords": ["KI"]}]
    fetcher = lambda url: FetchResult(url=url, status_code=200, text=rss)

    first, errs1 = run_news_trackers(trackers, existing_ids=set(), fetcher=fetcher)
    assert not errs1
    assert len(first) == 1 and first[0].is_new is True

    second, errs2 = run_news_trackers(trackers, existing_ids={first[0].id}, fetcher=fetcher)
    assert not errs2
    assert len(second) == 1 and second[0].is_new is False


def test_page_monitor_detects_changes_and_diff() -> None:
    monitors = [{"id": "m1", "name": "Changelog", "url": "https://example.com/log"}]
    res1, state1 = run_page_monitors(
        monitors,
        previous_state={},
        fetcher=lambda u: FetchResult(url=u, status_code=200, text="<main><p>Version 1.0</p></main>"),
    )
    assert len(res1) == 1 and res1[0].changed is False

    res2, state2 = run_page_monitors(
        monitors,
        previous_state=state1,
        fetcher=lambda u: FetchResult(url=u, status_code=200, text="<main><p>Version 1.0</p><p>Version 1.1 Neu</p></main>"),
    )
    assert len(res2) == 1 and res2[0].changed is True
    assert "+Version 1.1 Neu" in res2[0].diff_preview
    assert state2["m1"]["hash"] != state1["m1"]["hash"]


def test_end_to_end_demo_pipeline(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    data_dir = tmp_path / "data"
    docs_dir = tmp_path / "docs"

    dashboard = execute_pipeline(
        config_path=repo_root / "config.json",
        data_dir=data_dir,
        docs_dir=docs_dir,
        demo=True,
        notify=False,
    )

    assert dashboard["summary"]["mode"] == "demo"
    assert dashboard["summary"]["prices_checked"] == 3
    assert len(dashboard["summary"]["price_alerts"]) == 2
    assert dashboard["summary"]["news_new_count"] == 5
    assert len(dashboard["summary"]["pages_changed"]) == 1

    assert (data_dir / "prices.csv").exists()
    assert (data_dir / "news.json").exists()
    assert (data_dir / "pages_state.json").exists()
    assert (data_dir / "summary.json").exists()
    assert (data_dir / "latest_digest.md").exists()

    exported = json.loads((docs_dir / "data" / "dashboard.json").read_text(encoding="utf-8"))
    assert exported["summary"]["prices_checked"] == 3
    assert len(exported["prices"][0]["history"]) == 7
