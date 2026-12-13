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
python -m pytest -q                            # Tests
```

Die Datenbank und die Rohdaten liegen nicht im Repository; `import` erzeugt sie.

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
