# Pro Automation Hub

Dein modulares, serverloses Komplett-Paket für **Preis-Tracking**, **News-Monitoring**, **Webseiten-Änderungserkennung**, **Google-Sheets/Gmail-Automatisierung**, **Colab-Datenauswertung** und ein **Live-Dashboard** – komplett ohne eigenen Server.

- **Live-Dashboard (GitHub Pages):** https://late-bloomer420.github.io/pro-automation-hub/
- **Google Colab (1-Klick-Start):** https://colab.research.google.com/github/Late-bloomer420/pro-automation-hub/blob/main/notebooks/auswertung_colab.ipynb
- **Rohdaten JSON (für Apps Script):** https://raw.githubusercontent.com/Late-bloomer420/pro-automation-hub/main/docs/data/dashboard.json

## Architektur im Überblick

| Baustein | Aufgabe | Läuft wo? |
|---|---|---|
| `src/` + `config.json` | Preis-Tracker (JSON-LD/Meta/CSS/Regex), News-Tracker (RSS/Atom/Google News), Webseiten-Monitor (Hash & Diff) | GitHub Actions (6× täglich) & lokal |
| `.github/workflows/tracker.yml` | Führt alle Tracker alle 4 Stunden aus, aktualisiert `data/` & `docs/data/dashboard.json` und sendet Webhooks | GitHub Actions (kostenlos) |
| `docs/index.html` | Interaktives Dashboard mit Preisverläufen, News-Suche & Web-Monitor | GitHub Pages (kostenlos, 24/7) |
| `apps-script/Code.gs` | Synchronisiert Ergebnisse in Google Sheets + sendet täglichen Gmail-Digest (7:30 Uhr) & Sofort-Preisalarme | Google Apps Script (kostenlos, 24/7) |
| `notebooks/auswertung_colab.ipynb` | Preis-Charts, Schnäppchen-Analyse & News-Keyword-Trends | Google Colab |

---

## Schnellstart (Lokal / Demo-Modus)

```bash
# 1. Demo-Lauf starten (erzeugt realistische Beispieldaten + Dashboard-JSON)
python3 -m src.run_all --demo

# 2. Tests ausführen
pytest -v

# 3. Nur bestimmte Module testen (z.B. nur Preise und News)
python3 -m src.run_all --demo --only prices,news
```

---

## Live-Einrichtung in 4 kurzen Schritten

### 1. Eigene Ziele in `config.json` eintragen
Öffne `config.json` und ersetze die Beispiel-URLs durch deine echten Produkte, News-Themen/RSS-Feeds und zu überwachenden Webseiten.

### 2. Auf GitHub pushen & Automatik aktivieren
1. Neues GitHub-Repository anlegen und dieses Projekt pushen.
2. Unter **Settings -> Pages -> Source** den Branch `main` und den Ordner `/docs` wählen -> dein Dashboard ist sofort online.
3. Unter **Actions** den Workflow **Pro Automation Hub (Mehrmals täglich)** einmal manuell über **Run workflow** testen. Ab dann läuft er automatisch alle 4 Stunden (6× täglich).

### 3. Google Sheets & Gmail über Apps Script verbinden
1. Neues Google Sheet erstellen -> **Erweiterungen -> Apps Script**.
2. Inhalt aus `apps-script/Code.gs` hineinkopieren.
3. Oben in `CONFIG` deine GitHub-Raw-URL (`DEIN_USER/DEIN_REPO`) und optional deine E-Mail-Adresse eintragen.
4. Einmal die Funktion `setupTriggers` ausführen -> richtet automatisch den 4-Stunden-Sync + den täglichen 7:30-Uhr-Gmail-Digest ein.
   - *Optional für Sofort-Push:* Als Web-App bereitstellen und die URL als GitHub Secret `APPS_SCRIPT_WEBHOOK_URL` speichern.

### 4. Tiefere Analysen in Google Colab
Öffne `notebooks/auswertung_colab.ipynb` in [Google Colab](https://colab.research.google.com/), trage deine `GITHUB_RAW_BASE`-URL ein und starte alle Zellen für Charts und Trend-Analysen.
