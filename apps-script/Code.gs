/**
 * Pro Automation Hub – Google Apps Script (Google Sheets + Gmail)
 *
 * Funktionen:
 * 1. Pull-Modus: Lädt docs/data/dashboard.json automatisch aus deinem GitHub-Repo.
 * 2. Push-Modus (doPost): Empfängt Updates direkt per Webhook von GitHub Actions.
 * 3. Schreibt Preisverlauf, News, Webseiten-Änderungen & Übersicht sauber in Google Sheets.
 * 4. Sendet jeden Morgen (z. B. 7:30 Uhr) einen HTML-Digest per Gmail + Sofort-Alarme bei Preissturz.
 *
 * Einrichtung (2 Minuten):
 * - Neues Google Sheet öffnen -> Erweiterungen -> Apps Script -> diesen Code einfügen.
 * - Unten CONFIG anpassen (GitHub-URL & E-Mail-Adresse).
 * - Einmal Funktion `setupTriggers()` ausführen (erlaubt Zugriff & erstellt alle Zeitpläne).
 */

const CONFIG = {
  // Ersetze DEIN_USER/DEIN_REPO mit deinem GitHub-Repository (Branch ggf. main)
  GITHUB_DASHBOARD_JSON_URL:
    "https://raw.githubusercontent.com/DEIN_USER/DEIN_REPO/main/docs/data/dashboard.json",
  // Empfänger für Zusammenfassung & Preisalarme (leer = eigenes Google-Konto)
  RECIPIENT_EMAIL: "",
  // Uhrzeit für den täglichen Morgen-Digest (0-23)
  DAILY_DIGEST_HOUR: 7,
  // Sofort-E-Mail senden, wenn ein Zielpreis unterschritten oder eine Seite geändert wird
  SEND_INSTANT_ALERTS: true,
  // Optionales Secret für Webhook-Schutz (leer lassen zum Deaktivieren)
  WEBHOOK_TOKEN: "",
};

/**
 * Fügt ein eigenes Menü direkt in Google Sheets hinzu.
 */
function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu("Pro Automation Hub")
    .addItem("Jetzt aus GitHub synchronisieren", "syncFromGitHub")
    .addItem("Tages-Digest per Gmail senden", "sendDailyDigestEmail")
    .addSeparator()
    .addItem("Zeitpläne (Trigger) einrichten", "setupTriggers")
    .addItem("Alle Trigger entfernen", "clearTriggers")
    .addToUi();
}

/**
 * Richtet alle automatischen Zeitpläne per Ein-Klick ein:
 * - Alle 4 Stunden Sync aus GitHub
 * - Jeden Morgen um 7:30 Uhr (ca. 7:00-8:00) Gmail-Zusammenfassung
 */
function setupTriggers() {
  clearTriggers();

  ScriptApp.newTrigger("syncFromGitHub")
    .timeBased()
    .everyHours(4)
    .create();

  ScriptApp.newTrigger("sendDailyDigestEmail")
    .timeBased()
    .everyDays(1)
    .atHour(CONFIG.DAILY_DIGEST_HOUR)
    .nearMinute(30)
    .create();

  Logger.log("Trigger erfolgreich eingerichtet (Sync alle 4h + Morgen-Digest).");
}

/**
 * Löscht alle Projekt-Trigger dieses Scripts.
 */
function clearTriggers() {
  const triggers = ScriptApp.getProjectTriggers();
  triggers.forEach((t) => ScriptApp.deleteTrigger(t));
}

/**
 * Pull-Modus: Lädt die aktuelle dashboard.json von GitHub und aktualisiert alle Reiter.
 */
function syncFromGitHub() {
  const resp = UrlFetchApp.fetch(CONFIG.GITHUB_DASHBOARD_JSON_URL, {
    muteHttpExceptions: true,
  });
  if (resp.getResponseCode() !== 200) {
    throw new Error(
      "GitHub-Abruf fehlgeschlagen (HTTP " + resp.getResponseCode() + "): " + CONFIG.GITHUB_DASHBOARD_JSON_URL
    );
  }
  const payload = JSON.parse(resp.getContentText());
  processDashboardPayload_(payload);
}

/**
 * Push-Modus: Als Web-App bereitstellen ("Ausführen als: Ich", "Zugriff: Jeder")
 * und die URL als GitHub Secret `APPS_SCRIPT_WEBHOOK_URL` hinterlegen.
 */
function doPost(e) {
  try {
    if (CONFIG.WEBHOOK_TOKEN) {
      const token = (e && e.parameter && e.parameter.token) || "";
      if (token !== CONFIG.WEBHOOK_TOKEN) {
        return ContentService.createTextOutput(
          JSON.stringify({ ok: false, error: "Unauthorized" })
        ).setMimeType(ContentService.MimeType.JSON);
      }
    }

    const payload = JSON.parse(e.postData.contents);
    processDashboardPayload_(payload);
    return ContentService.createTextOutput(
      JSON.stringify({ ok: true, synced_at: new Date().toISOString() })
    ).setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService.createTextOutput(
      JSON.stringify({ ok: false, error: String(err) })
    ).setMimeType(ContentService.MimeType.JSON);
  }
}

/**
 * Verarbeitet das JSON-Payload und aktualisiert alle Google-Sheets-Reiter.
 */
function processDashboardPayload_(payload) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const summary = payload.summary || {};

  // 1. Reiter "Preise" (Verlauf anhängen ohne Duplikate anhand timestamp+tracker_id)
  const priceSheet = getOrCreateSheet_(ss, "Preise", [
    "Zeitpunkt",
    "Tracker-ID",
    "Produkt",
    "Aktueller Preis",
    "Zielpreis",
    "Währung",
    "Alarm?",
    "Delta",
    "Status",
    "URL",
  ]);
  const existingPriceKeys = getColumnKeySet_(priceSheet, 1, 2);
  const priceRows = [];
  (payload.prices || []).forEach((p) => {
    const key = p.timestamp + "|" + p.tracker_id;
    if (!existingPriceKeys.has(key)) {
      priceRows.push([
        p.timestamp || "",
        p.tracker_id || "",
        p.name || "",
        p.price !== null && p.price !== undefined ? p.price : "",
        p.target_price !== null && p.target_price !== undefined ? p.target_price : "",
        p.currency || "EUR",
        p.is_alert ? "JA (ALARM)" : "Nein",
        p.delta || 0,
        p.status || "",
        p.url || "",
      ]);
    }
  });
  if (priceRows.length > 0) {
    priceSheet.getRange(priceSheet.getLastRow() + 1, 1, priceRows.length, priceRows[0].length).setValues(priceRows);
  }

  // 2. Reiter "News" (Dedupliziert über ID)
  const newsSheet = getOrCreateSheet_(ss, "News", [
    "ID",
    "Quelle",
    "Titel",
    "Keywords",
    "Veröffentlicht",
    "Link",
    "Zusammenfassung",
  ]);
  const existingNewsIds = getColumnKeySet_(newsSheet, 1, null);
  const newsRows = [];
  (payload.news || []).forEach((n) => {
    if (n.id && !existingNewsIds.has(String(n.id))) {
      newsRows.push([
        n.id,
        n.source_name || "",
        n.title || "",
        (n.matched_keywords || []).join(", "),
        n.published || "",
        n.link || "",
        n.summary || "",
      ]);
    }
  });
  if (newsRows.length > 0) {
    newsSheet.getRange(newsSheet.getLastRow() + 1, 1, newsRows.length, newsRows[0].length).setValues(newsRows);
  }

  // 3. Reiter "Web-Monitor"
  const pageSheet = getOrCreateSheet_(ss, "Web-Monitor", [
    "Zeitpunkt",
    "Monitor-ID",
    "Seite",
    "Geändert?",
    "Status",
    "URL",
    "Diff-Vorschau",
  ]);
  const pageRows = (payload.pages || []).map((pg) => [
    pg.timestamp || "",
    pg.monitor_id || "",
    pg.name || "",
    pg.changed ? "GEÄNDERT" : "Unverändert",
    pg.status || "",
    pg.url || "",
    (pg.diff_preview || "").slice(0, 500),
  ]);
  if (pageRows.length > 0) {
    pageSheet.getRange(pageSheet.getLastRow() + 1, 1, pageRows.length, pageRows[0].length).setValues(pageRows);
  }

  // 4. Reiter "Übersicht" aktualisieren
  const overview = getOrCreateSheet_(ss, "Übersicht", ["Kennzahl", "Wert"]);
  overview.clearContents();
  overview.getRange(1, 1, 7, 2).setValues([
    ["Kennzahl", "Wert"],
    ["Letzter Lauf (UTC)", summary.run_at || ""],
    ["Modus", summary.mode || "live"],
    ["Geprüfte Preise", summary.prices_checked || 0],
    ["Aktive Preisalarme", (summary.price_alerts || []).length],
    ["Neue News im letzten Lauf", summary.news_new_count || 0],
    ["Geänderte Webseiten", (summary.pages_changed || []).length],
  ]);

  // Sofort-Alarm bei Preissturz oder Webseiten-Änderung
  if (CONFIG.SEND_INSTANT_ALERTS) {
    maybeSendInstantAlert_(payload);
  }
}

/**
 * Sendet eine Sofort-E-Mail, wenn neue Preisalarme oder Webseiten-Änderungen vorliegen.
 */
function maybeSendInstantAlert_(payload) {
  const summary = payload.summary || {};
  const alerts = summary.price_alerts || [];
  const changedPages = summary.pages_changed || [];
  if (alerts.length === 0 && changedPages.length === 0) {
    return;
  }

  // Verhindere doppelte Alarm-Mails für exakt denselben Lauf
  const props = PropertiesService.getScriptProperties();
  const lastAlertRun = props.getProperty("LAST_ALERT_RUN_AT");
  if (lastAlertRun === summary.run_at) {
    return;
  }

  const recipient = CONFIG.RECIPIENT_EMAIL || Session.getActiveUser().getEmail();
  if (!recipient) return;

  let html = "<h2>Pro Automation Hub – Sofort-Alarm</h2>";
  if (alerts.length > 0) {
    html += "<h3>Preisalarme</h3><ul>";
    alerts.forEach((a) => {
      html += `<li><b>${escapeHtml_(a.name)}</b>: <b>${a.price} ${a.currency}</b> (Ziel: &le; ${a.target_price} ${a.currency}) – <a href="${a.url}">Zum Angebot</a></li>`;
    });
    html += "</ul>";
  }

  if (changedPages.length > 0) {
    html += "<h3>Geänderte Webseiten</h3><ul>";
    changedPages.forEach((p) => {
      html += `<li><b>${escapeHtml_(p.name)}</b> – <a href="${p.url}">Seite öffnen</a><pre style="background:#f4f4f5;padding:8px;border-radius:6px;">${escapeHtml_(p.diff_preview || "")}</pre></li>`;
    });
    html += "</ul>";
  }

  GmailApp.sendEmail(recipient, "[Alarm] Preissturz oder Seitenänderung erkannt", "Bitte HTML-Ansicht öffnen.", {
    htmlBody: html,
  });
  props.setProperty("LAST_ALERT_RUN_AT", summary.run_at || new Date().toISOString());
}

/**
 * Sendet jeden Morgen eine kompakte HTML-Zusammenfassung aus dem Google Sheet per Gmail.
 */
function sendDailyDigestEmail() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const recipient = CONFIG.RECIPIENT_EMAIL || Session.getActiveUser().getEmail();
  if (!recipient) return;

  const priceSheet = ss.getSheetByName("Preise");
  const newsSheet = ss.getSheetByName("News");

  let html = `
    <div style="font-family:Arial,sans-serif;max-width:640px;color:#111827;">
      <h2 style="margin-bottom:4px;">Guten Morgen – dein Pro Automation Hub Digest</h2>
      <p style="color:#6b7280;margin-top:0;">Stand: ${new Date().toLocaleString("de-AT")}</p>
  `;

  if (priceSheet && priceSheet.getLastRow() > 1) {
    const lastRows = priceSheet
      .getRange(Math.max(2, priceSheet.getLastRow() - 9), 1, Math.min(10, priceSheet.getLastRow() - 1), 10)
      .getValues()
      .reverse();
    html += "<h3>Aktuelle Preise</h3><table style='border-collapse:collapse;width:100%;font-size:13px;'>";
    html += "<tr style='background:#f3f4f6;text-align:left;'><th style='padding:6px;'>Produkt</th><th style='padding:6px;'>Preis</th><th style='padding:6px;'>Ziel</th><th style='padding:6px;'>Status</th></tr>";
    const seenProducts = new Set();
    lastRows.forEach((r) => {
      if (seenProducts.has(r[1])) return;
      seenProducts.add(r[1]);
      const badge = r[6] === "JA (ALARM)" ? "<b style='color:#059669;'>ALARM</b>" : "OK";
      html += `<tr style='border-bottom:1px solid #e5e7eb;'><td style='padding:6px;'><a href="${r[9]}">${escapeHtml_(r[2])}</a></td><td style='padding:6px;'>${r[3]} ${r[5]}</td><td style='padding:6px;'>${r[4]} ${r[5]}</td><td style='padding:6px;'>${badge}</td></tr>`;
    });
    html += "</table>";
  }

  if (newsSheet && newsSheet.getLastRow() > 1) {
    const newsRows = newsSheet
      .getRange(Math.max(2, newsSheet.getLastRow() - 7), 1, Math.min(8, newsSheet.getLastRow() - 1), 7)
      .getValues()
      .reverse();
    html += "<h3>Neueste Artikel</h3><ul>";
    newsRows.forEach((r) => {
      html += `<li style="margin-bottom:6px;"><a href="${r[5]}"><b>${escapeHtml_(r[2])}</b></a> <span style="color:#6b7280;">(${escapeHtml_(r[1])})</span></li>`;
    });
    html += "</ul>";
  }

  html += `<p style="margin-top:16px;font-size:12px;color:#6b7280;">Vollständige Tabelle: <a href="${ss.getUrl()}">Google Sheet öffnen</a></p></div>`;

  GmailApp.sendEmail(recipient, "Dein täglicher Preis- & News-Digest", "Bitte HTML-Ansicht öffnen.", {
    htmlBody: html,
  });
}

function getOrCreateSheet_(ss, name, headers) {
  let sheet = ss.getSheetByName(name);
  if (!sheet) {
    sheet = ss.insertSheet(name);
    sheet.getRange(1, 1, 1, headers.length).setValues([headers]);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
  }
  return sheet;
}

function getColumnKeySet_(sheet, col1, col2) {
  const keys = new Set();
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return keys;
  const maxCol = col2 ? Math.max(col1, col2) : col1;
  const values = sheet.getRange(2, 1, lastRow - 1, maxCol).getValues();
  values.forEach((row) => {
    const k = col2 ? row[col1 - 1] + "|" + row[col2 - 1] : String(row[col1 - 1]);
    keys.add(k);
  });
  return keys;
}

function escapeHtml_(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
