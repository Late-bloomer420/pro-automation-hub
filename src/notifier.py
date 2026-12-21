"""Benachrichtigungen über Webhooks (Google Apps Script / Discord) und Digest-Berichte."""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any


def build_markdown_digest(dashboard: dict[str, Any]) -> str:
    """Erstellt einen kompakten Markdown-Bericht für Logs, GitHub Step Summary oder Chat."""
    summary = dashboard.get("summary", {})
    lines = [
        f"# {dashboard.get('project_name', 'Pro Automation Hub')} – Laufbericht",
        f"- **Zeitpunkt (UTC):** {summary.get('run_at', '-')}",
        f"- **Modus:** `{summary.get('mode', 'live')}`",
        f"- **Preise geprüft:** {summary.get('prices_checked', 0)} (Alarme: {len(summary.get('price_alerts', []))})",
        f"- **Neue News:** {summary.get('news_new_count', 0)} (Gesamt gespeichert: {summary.get('news_total_count', 0)})",
        f"- **Webseiten geprüft:** {summary.get('pages_checked', 0)} (Änderungen: {len(summary.get('pages_changed', []))})",
        "",
    ]

    alerts = summary.get("price_alerts", [])
    if alerts:
        lines.append("## Preisalarme")
        for alert in alerts:
            lines.append(
                f"- **{alert['name']}**: {alert['price']:.2f} {alert['currency']} "
                f"(Ziel: <= {alert['target_price']:.2f} {alert['currency']}) – {alert['url']}"
            )
        lines.append("")

    changed_pages = summary.get("pages_changed", [])
    if changed_pages:
        lines.append("## Webseiten-Änderungen")
        for page in changed_pages:
            lines.append(f"- **{page['name']}** geändert ({page['url']})")
        lines.append("")

    new_news = [n for n in dashboard.get("news", []) if n.get("is_new")][:8]
    if new_news:
        lines.append("## Neue News-Highlights")
        for item in new_news:
            kws = ", ".join(item.get("matched_keywords", []))
            kw_suffix = f" `[{kws}]`" if kws else ""
            lines.append(f"- [{item['title']}]({item['link']}) ({item['source_name']}){kw_suffix}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def post_json_webhook(url: str, payload: dict[str, Any], timeout: int = 15) -> int:
    """Sendet ein JSON-Payload per HTTP POST an einen Webhook (z. B. Apps Script oder Discord)."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return getattr(resp, "status", 200)


def dispatch_notifications(config: dict[str, Any], dashboard: dict[str, Any]) -> list[str]:
    """Sendet Benachrichtigungen an konfigurierte Webhook-Umgebungsvariablen."""
    notif_cfg = config.get("notifications", {})
    summary = dashboard.get("summary", {})
    has_alerts = bool(summary.get("price_alerts")) or bool(summary.get("pages_changed")) or summary.get("news_new_count", 0) > 0

    if notif_cfg.get("send_only_on_alerts") and not has_alerts:
        return ["Keine neuen Ereignisse – Webhook übersprungen."]

    statuses: list[str] = []

    apps_script_env = notif_cfg.get("apps_script_webhook_env", "APPS_SCRIPT_WEBHOOK_URL")
    apps_script_url = os.environ.get(apps_script_env, "").strip()
    if apps_script_url:
        code = post_json_webhook(apps_script_url, dashboard)
        statuses.append(f"Apps Script Webhook gesendet (HTTP {code})")

    discord_env = notif_cfg.get("discord_webhook_env", "DISCORD_WEBHOOK_URL")
    discord_url = os.environ.get(discord_env, "").strip()
    if discord_url:
        digest = build_markdown_digest(dashboard)[:1900]
        code = post_json_webhook(discord_url, {"content": digest})
        statuses.append(f"Discord Webhook gesendet (HTTP {code})")

    return statuses
