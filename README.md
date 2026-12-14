# Bundesliga AI – Phase 1 (Daten + Basismodelle)

Forschungs- und Simulationsprojekt: Bundesliga-Spiele statistisch modellieren und die
Prognosen mit 1X2-Marktquoten vergleichen. **Keine Wettabgabe, kein Einsatzrechner,
keine Tipico-Kontoanbindung.**

## Schnellstart

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m bundesliga_ai.cli import             # Rohdaten laden + archivieren, Datenbank neu aufbauen
python -m bundesliga_ai.cli import --offline   # Datenbank nur aus data/raw/ reproduzieren
python -m bundesliga_ai.cli evaluate           # Modelle walk-forward trainieren und testen (~1 Min.)
python -m bundesliga_ai.cli predict            # Prognosen für die laufende Saison (nach evaluate)
python -m bundesliga_ai.cli market-blend       # Phase 3: Marktquoten als Modelleingabe (Stacking)
python -m bundesliga_ai.cli injuries           # Phase 4: Verletzungen/Sperren (API-Football, Schlüssel nur per API_FOOTBALL_KEY)
python -m pytest -q                            # Tests
uvicorn bundesliga_ai.api:app --host 0.0.0.0 --port 8000   # Web-App starten
```

Die Datenbank und die Rohdaten liegen nicht im Repository (`data/` ist ignoriert);
der erste `import` erzeugt sie in etwa 30 Sekunden.

## iPhone-App ohne PC (GitHub Pages)

Der Workflow `.github/workflows/pages.yml` lädt zweimal täglich die aktuellen Daten
(offizielle Quellen Football-Data und OpenLigaDB), wertet die Modelle aus, erstellt die
Prognosen und veröffentlicht die App als statische Seite:

**https://w4cf2z7k76-ai.github.io/bundesliga-ai-/**

Am iPhone in Safari öffnen → *Teilen* → *Zum Home-Bildschirm*. Manuell aktualisieren:
GitHub → *Actions* → *Daten aktualisieren und App veröffentlichen* → *Run workflow*.
Einstellung im Repo: *Settings → Pages → Source: GitHub Actions*.

Hinweis: Die Seite ist öffentlich erreichbar (wie das Repository). Die Datenbank wird nicht veröffentlicht.

## Web-App lokal (optional)

Nach dem Start `http://localhost:8000` im Browser öffnen. Am iPhone im selben WLAN
`http://<IP-Adresse-des-PCs>:8000` aufrufen (die IP zeigt z. B. `ipconfig` / `ifconfig`)
und in Safari über *Teilen → Zum Home-Bildschirm* als App ablegen.

| Ansicht | Inhalt |
|---|---|
| Spieltag | Spiele je Saison und Spieltag, Ergebnis, Modell- und Marktverteilung, Warnung bei veralteten Daten |
| Spielanalyse | Quoten je Anbieter mit Zeitpunkt, normierte Marktwerte, alle Modelle, Form, Quellen |
| Modell-Labor | Kennzahlen Validierung/Test, Abstand zum Markt mit Intervall, Kalibrierungsdiagramm |
| Systemstatus | Datenaktualität, Quellen mit Abrufzeit und Hash, Datenprobleme |

API (nur lesend): `/api/matches`, `/api/matches/{id}/analysis`, `/api/models`,
`/api/evaluation`, `/api/status`, `/api/seasons`, `/api/teams`; Dokumentation unter `/docs`.

Fehlen Ergebnisse vergangener Spiele der laufenden Saison, gilt der Datenstand als
veraltet: Die App blendet Prognosen für offene Spiele aus, statt mit alten Daten zu schätzen.
Spiele ohne Quoten zeigen keinen Marktvergleich.

Ergebnisse: `reports/import_report.md`, `reports/evaluation_report.md`,
`reports/evaluation_summary.json`, Datenbank `data/bundesliga.db` (SQLite).

## Aufbau

| Datei | Aufgabe |
|---|---|
| `bundesliga_ai/sources.py` | Download, unveränderte Archivierung in `data/raw/` mit SHA-256, Abrufzeit und `.meta.json` |
| `bundesliga_ai/importer.py` | Football-Data-CSV, openfootball-JSON, OpenLigaDB-JSON → normalisierte Tabellen; Konflikte → `data_issues` |
| `bundesliga_ai/teams.py` | Zuordnungstabelle Vereinsnamen → `team_id`; unbekannte Namen werden abgelehnt |
| `bundesliga_ai/db.py` | SQLite-Schema (teams, matches, odds_snapshots, predictions, evaluation_runs, …) |
| `bundesliga_ai/models.py` | Liga-Baseline, Elo (+ geordnetes Logit), Poisson (zeitgewichtet), Marktquoten normiert |
| `bundesliga_ai/api.py`, `static/` | FastAPI-Backend und Web-Oberfläche |
| `bundesliga_ai/export_static.py` | Statischer Export der App für GitHub Pages |
| `bundesliga_ai/evaluate.py` | Log Loss, Brier, RPS, Accuracy, Kalibrierung, Bootstrap über Spielwochen |

## Datenquellen und Stand

- **Football-Data** (Ergebnisse + Quoten, Primärquelle). Offizielle URL
  `football-data.co.uk/mmz4281/<saison>/D1.csv` wird zuerst versucht. War sie nicht
  erreichbar, wurde ein öffentlicher GitHub-Spiegel verwendet; das steht im Importbericht
  bei jeder Datei. Wenn der Import auf einem Rechner mit freiem Internet läuft, wird
  automatisch die offizielle Quelle verwendet.
- **openfootball/football.json** (Spielplan, Spieltag, Anstoßzeit, Ergebnisse) als
  unabhängige Gegenprüfung: 3.060 von 3.060 Ergebnissen 2016/17–2025/26 stimmen überein.
- **OpenLigaDB**: Adapter ist fertig und getestet, die API war aus der Build-Umgebung
  nicht erreichbar. Läuft automatisch mit, sobald erreichbar.
- **Tipico**: nicht in Football-Data enthalten. Marktvergleich = Durchschnitt mehrerer
  Anbieter und Pinnacle. Tipico-Aussagen bleiben offen (Projektplan, Woche 5).

## Abweichungen vom Projektplan

- Historie beginnt 2016/17 (früher war über die erreichbare Quelle nicht verfügbar).
  Zeitfenster daher: Training 2016/17–2018/19, Validierung 2019/20–2022/23,
  gesperrter Test 2023/24–2025/26 (festgeschrieben in `evaluate.py`).
- SQLite über die Standardbibliothek statt SQLAlchemy (weniger Abhängigkeiten; Schema identisch).
- Football-Data nennt keinen exakten Erhebungszeitpunkt der Vorab-Quoten
  (laut Quelle i. d. R. Freitag/Dienstag vor dem Spieltag); `observed_at` bleibt daher leer.

## Phase 2: Verbesserungsversuche

`python -m bundesliga_ai.cli experiments` testet fünf Ideen einzeln gegen das bisherige Modell
(Parameter nur auf der Validierung gewählt, dann einmal im gesperrten Test geprüft).
Ergebnis in `reports/experiments_report.md` und in der App unter *Modell-Labor*.

| Idee | Ergebnis |
|---|---|
| 1 Torschüsse aufs Tor in der Poisson-Zielgröße („xG light“) | kein messbarer Gewinn |
| 2 Aufsteiger über 2.-Liga-Daten (Elo-Bonus bzw. gemeinsames Poisson) | kein Gewinn |
| 3 Dixon-Coles statt Poisson | besser – übernommen |
| 4 Elo mit Tordifferenz und eigenem Heimvorteil je Team | besser – übernommen |
| 5 Gelernte Kombination (Elo, Poisson, Schüsse, Form, Ruhetage) | Test besser, Validierung schlechter – nicht übernommen |

Das App-Modell ist seitdem `elo+dc-mean-v2` (Mittel aus Elo v2 und Dixon-Coles). Die 2. Bundesliga
wird nur als Trainingsdaten geladen (Tabelle `matches_bl2`), nie bewertet.
