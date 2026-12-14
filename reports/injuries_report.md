# Phase 4: Verletzungen und Sperren (API-Football)

Erstellt: 2026-12-14T07:52:00+00:00 (UTC). Quelle: API-Football v3, Liga 78, Rohdaten mit Abrufzeit und SHA-256 unter data/raw/api-football/ (nicht im öffentlichen Repo). Plan: Free, Abfragen in diesem Lauf: 11.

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

Saisons mit verwertbaren Ausfalldaten: 2022/23, 2023/24, 2024/25.

## Ergebnis (gemeinsame Spiele mit Ausfalldaten)

Log Loss, kleiner ist besser. Δ mit 95-%-Intervall (Bootstrap über Spielwochen), negativ = besser.

| Modell | Val Log Loss | Test Log Loss | Δ Test vs. App | Δ Test vs. Markt | Δ Test vs. eigene Kontrolle |
|---|---|---|---|---|---|
| App-Modell (elo+dc-mean-v2) | – | 0.9968 | +0.0000 [+0.0000, +0.0000] | +0.0283 [+0.0174, +0.0393] | – |
| Markt Ø vorab | – | 0.9685 | -0.0283 [-0.0393, -0.0174] | +0.0000 [+0.0000, +0.0000] | – |
| App + nur Kalibrierung (Kontrolle) | – | 1.0006 | +0.0038 [-0.0005, +0.0084] | +0.0321 [+0.0202, +0.0439] | +0.0000 [+0.0000, +0.0000] |
| App + Ausfälle | – | 0.9993 | +0.0025 [-0.0071, +0.0117] | +0.0308 [+0.0181, +0.0435] | -0.0013 [-0.0100, +0.0075] |
| Markt + nur Kalibrierung (Kontrolle) | – | 0.9721 | -0.0247 [-0.0359, -0.0132] | +0.0036 [-0.0025, +0.0101] | +0.0000 [+0.0000, +0.0000] |
| Markt + Ausfälle | – | 0.9709 | -0.0259 [-0.0416, -0.0106] | +0.0024 [-0.0081, +0.0127] | -0.0013 [-0.0104, +0.0079] |

Die Kontrollmodelle lernen dieselbe Nachkalibrierung (Heim-/Auswärts-Verschiebung), aber ohne Ausfälle. Nur was „+ Ausfälle“ darüber hinaus gewinnt, stammt aus den Verletzungsdaten.


Test: 612 Spiele, Saisons 2023/24, 2024/25.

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
- **Markt + nur Kalibrierung (Kontrolle)**: Merkmale: Kontrolle: ohne Ausfälle (nur Kalibrierung), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [0.0, 0.0419, -0.1556], 2024: [0.0, -0.0746, -0.1959]}
- **Markt + Ausfälle**: Merkmale: Fehlende (Diff.), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0547, 0.0296, -0.1738], 2024: [-0.053, -0.0887, -0.2092]}
