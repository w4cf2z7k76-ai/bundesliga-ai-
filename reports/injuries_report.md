# Phase 4: Verletzungen und Sperren (API-Football)

Erstellt: 2026-12-15T06:33:03+00:00 (UTC). Quelle: API-Football v3, Liga 78, Rohdaten mit Abrufzeit und SHA-256 unter data/raw/api-football/ (nicht im öffentlichen Repo). Plan: Free, Abfragen in diesem Lauf: 41.

## Verfügbarkeit je Saison

| Saison | laut /leagues | Abruf | Ausfälle | Spiele |
|---|---|---|---|---|
| 2016/17 | False | keine Verletzungsdaten laut /leagues | – | – |
| 2017/18 | False | keine Verletzungsdaten laut /leagues | – | – |
| 2018/19 | False | keine Verletzungsdaten laut /leagues | – | – |
| 2019/20 | False | keine Verletzungsdaten laut /leagues | – | – |
| 2020/21 | True | nicht verfügbar – plan: Free plans do not have access to this season, try from 2022 to 2024. | 0 | – |
| 2021/22 | True | nicht verfügbar – plan: Free plans do not have access to this season, try from 2022 to 2024. | 0 | – |
| 2022/23 | True | ok | 2372 | 308 |
| 2023/24 | True | ok | 2701 | 308 |
| 2024/25 | True | ok | 2638 | 308 |
| 2025/26 | True | nicht verfügbar – plan: Free plans do not have access to this season, try from 2022 to 2024. | 0 | – |
Spielerminuten 2022/23: 332 Spieler aus 19 Vereinen, unvollständig bei 12 Vereinen (gewichtete Merkmale fehlen dann).
Spielerminuten 2023/24: 0 Spieler aus 19 Vereinen, unvollständig bei 19 Vereinen (gewichtete Merkmale fehlen dann).

Saisons mit verwertbaren Ausfalldaten: 2022/23, 2023/24, 2024/25.

## Ergebnis (gemeinsame Spiele mit Ausfalldaten)

Log Loss, kleiner ist besser. Δ mit 95-%-Intervall (Bootstrap über Spielwochen), negativ = besser.

| Modell | Val Log Loss | Test Log Loss | Δ Test vs. App | Δ Test vs. Markt | Δ Test vs. eigene Kontrolle |
|---|---|---|---|---|---|
| App-Modell (elo+dc-mean-v2) | – | – | – | – | – |
| Markt Ø vorab | – | – | – | – | – |
| App + nur Kalibrierung (Kontrolle) | – | – | – | – | – |
| App + Ausfälle | – | – | – | – | – |
| App + Fehlende (Diff.) [Hinweis] | – | – | – | – | – |
| App + Fehlende + Fragliche (Diff.) [Hinweis] | – | – | – | – | – |
| App + Fehlende gewichtet nach Minuten (Diff.) [Hinweis] | – | – | – | – | – |
| App + Fehlende Stammspieler (Diff.) [Hinweis] | – | – | – | – | – |
| Markt + nur Kalibrierung (Kontrolle) | – | – | – | – | – |
| Markt + Ausfälle | – | – | – | – | – |
| Markt + Fehlende (Diff.) [Hinweis] | – | – | – | – | – |
| Markt + Fehlende + Fragliche (Diff.) [Hinweis] | – | – | – | – | – |
| Markt + Fehlende gewichtet nach Minuten (Diff.) [Hinweis] | – | – | – | – | – |
| Markt + Fehlende Stammspieler (Diff.) [Hinweis] | – | – | – | – | – |

Die Kontrollmodelle lernen dieselbe Nachkalibrierung (Heim-/Auswärts-Verschiebung), aber ohne Ausfälle. Nur was „+ Ausfälle“ darüber hinaus gewinnt, stammt aus den Verletzungsdaten.


**Keine Validierung möglich:** Die erste Saison mit Ausfalldaten wird nur zum Lernen gebraucht, danach bleiben nur Test-Saisons. Die Einstellungen unten sind deshalb nicht gewählt, sondern der erste Rastereintrag (Voreinstellung). Ein Test nach der festgeschriebenen Regel ist so nicht möglich.

## Entscheidung

- App + Ausfälle schlägt App (Übernahmeregel): **nein**
- App + Ausfälle schlägt auch die Kontrolle ohne Ausfälle: **nein**
- Markt + Ausfälle schlägt Markt: **nein**
- Markt + Ausfälle schlägt auch die Kontrolle ohne Ausfälle: **nein**

Regel: ≥ 0,0005 besser auf der Validierung UND besser im Test. Achtung: Die Validierung umfasst nur die Saisons mit Ausfalldaten, nicht den ganzen festgeschriebenen Zeitraum.

Vorbehalt: Ob jede Ausfallmeldung vor Anpfiff bekannt war, ist nicht belegt; ein Gewinn wäre eine Obergrenze. Gezählt werden Spieler, nicht ihre Bedeutung (Stammspieler vs. Ersatz).

## Einstellungen (nur auf Validierung gewählt)

- **App + nur Kalibrierung (Kontrolle)**: Merkmale: Kontrolle: ohne Ausfälle (nur Kalibrierung), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [0.0, 0.0623, -0.1155], 2024: [0.0, -0.0386, -0.1029]}
- **App + Ausfälle**: Merkmale: Fehlende (Diff.), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0517, 0.0514, -0.1328], 2024: [-0.0523, -0.0516, -0.1165]}
- **App + Fehlende (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0505, 0.0533, -0.0998], 2024: [-0.0516, -0.0351, -0.0924]}
- **App + Fehlende + Fragliche (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0471, 0.0901, 0.0587, -0.105], 2024: [-0.0515, 0.0039, -0.0349, -0.0923]}
- **App + Fehlende gewichtet nach Minuten (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {}
- **App + Fehlende Stammspieler (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {}
- **Markt + nur Kalibrierung (Kontrolle)**: Merkmale: Kontrolle: ohne Ausfälle (nur Kalibrierung), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [0.0, 0.0419, -0.1556], 2024: [0.0, -0.0746, -0.1959]}
- **Markt + Ausfälle**: Merkmale: Fehlende (Diff.), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0547, 0.0296, -0.1738], 2024: [-0.053, -0.0887, -0.2092]}
- **Markt + Fehlende (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0533, 0.0416, -0.1264], 2024: [-0.052, -0.0597, -0.1658]}
- **Markt + Fehlende + Fragliche (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0492, 0.1156, 0.0484, -0.1318], 2024: [-0.0513, 0.0234, -0.0583, -0.1653]}
- **Markt + Fehlende gewichtet nach Minuten (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {}
- **Markt + Fehlende Stammspieler (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {}
