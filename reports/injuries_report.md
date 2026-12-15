# Phase 4: Verletzungen und Sperren (API-Football)

Erstellt: 2026-12-15T06:50:21+00:00 (UTC). Quelle: API-Football v3, Liga 78, Rohdaten mit Abrufzeit und SHA-256 unter data/raw/api-football/ (nicht im öffentlichen Repo). Plan: Free, Abfragen in diesem Lauf: 1.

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
Spielerminuten 2022/23: 833 Spieler aus 19 Vereinen; bei 1 Verein(en) nur die ersten 60 Kadereinträge (Gratis-Plan max. 3 Seiten), fehlende Spieler mit Standardgewicht 0.25.
Spielerminuten 2023/24: 879 Spieler aus 19 Vereinen; bei 1 Verein(en) nur die ersten 60 Kadereinträge (Gratis-Plan max. 3 Seiten), fehlende Spieler mit Standardgewicht 0.25.

Saisons mit verwertbaren Ausfalldaten: 2022/23, 2023/24, 2024/25.

## Ergebnis (gemeinsame Spiele mit Ausfalldaten)

Log Loss, kleiner ist besser. Δ mit 95-%-Intervall (Bootstrap über Spielwochen), negativ = besser.

| Modell | Val Log Loss | Test Log Loss | Δ Test vs. App | Δ Test vs. Markt | Δ Test vs. eigene Kontrolle |
|---|---|---|---|---|---|
| App-Modell (elo+dc-mean-v2) | – | 0.9968 | +0.0000 [+0.0000, +0.0000] | +0.0283 [+0.0174, +0.0393] | – |
| Markt Ø vorab | – | 0.9685 | -0.0283 [-0.0393, -0.0174] | +0.0000 [+0.0000, +0.0000] | – |
| App + nur Kalibrierung (Kontrolle) | – | 1.0006 | +0.0038 [-0.0005, +0.0084] | +0.0321 [+0.0202, +0.0439] | +0.0000 [+0.0000, +0.0000] |
| App + Ausfälle | – | 0.9993 | +0.0025 [-0.0071, +0.0117] | +0.0308 [+0.0181, +0.0435] | -0.0013 [-0.0100, +0.0075] |
| App + Fehlende (Diff.) [Hinweis] | – | 0.9985 | +0.0017 [-0.0073, +0.0110] | +0.0300 [+0.0179, +0.0425] | -0.0021 [-0.0108, +0.0070] |
| App + Fehlende + Fragliche (Diff.) [Hinweis] | – | 1.0029 | +0.0061 [-0.0034, +0.0154] | +0.0344 [+0.0216, +0.0475] | +0.0023 [-0.0068, +0.0114] |
| App + Fehlende gewichtet nach Minuten (Diff.) [Hinweis] | – | 1.0052 | +0.0084 [-0.0075, +0.0241] | +0.0367 [+0.0214, +0.0520] | +0.0046 [-0.0112, +0.0203] |
| App + Fehlende Stammspieler (Diff.) [Hinweis] | – | 1.0162 | +0.0194 [+0.0028, +0.0367] | +0.0477 [+0.0307, +0.0650] | +0.0156 [-0.0013, +0.0327] |
| Markt + nur Kalibrierung (Kontrolle) | – | 0.9721 | -0.0247 [-0.0359, -0.0132] | +0.0036 [-0.0025, +0.0101] | +0.0000 [+0.0000, +0.0000] |
| Markt + Ausfälle | – | 0.9709 | -0.0259 [-0.0416, -0.0106] | +0.0024 [-0.0081, +0.0127] | -0.0013 [-0.0104, +0.0079] |
| Markt + Fehlende (Diff.) [Hinweis] | – | 0.9703 | -0.0265 [-0.0423, -0.0114] | +0.0018 [-0.0080, +0.0115] | -0.0019 [-0.0111, +0.0075] |
| Markt + Fehlende + Fragliche (Diff.) [Hinweis] | – | 0.9761 | -0.0207 [-0.0361, -0.0057] | +0.0076 [-0.0028, +0.0175] | +0.0039 [-0.0056, +0.0139] |
| Markt + Fehlende gewichtet nach Minuten (Diff.) [Hinweis] | – | 0.9781 | -0.0187 [-0.0420, +0.0044] | +0.0096 [-0.0071, +0.0261] | +0.0059 [-0.0106, +0.0227] |
| Markt + Fehlende Stammspieler (Diff.) [Hinweis] | – | 0.9870 | -0.0098 [-0.0326, +0.0140] | +0.0185 [+0.0009, +0.0358] | +0.0148 [-0.0022, +0.0319] |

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
- **App + Fehlende (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0505, 0.0533, -0.0998], 2024: [-0.0516, -0.0351, -0.0924]}
- **App + Fehlende + Fragliche (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0471, 0.0901, 0.0587, -0.105], 2024: [-0.0515, 0.0039, -0.0349, -0.0923]}
- **App + Fehlende gewichtet nach Minuten (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.2492, 0.0522, -0.0977], 2024: [-0.1521, -0.0314, -0.0828]}
- **App + Fehlende Stammspieler (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.2226, 0.0491, -0.1027], 2024: [-0.1124, -0.0289, -0.0854]}
- **Markt + nur Kalibrierung (Kontrolle)**: Merkmale: Kontrolle: ohne Ausfälle (nur Kalibrierung), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [0.0, 0.0419, -0.1556], 2024: [0.0, -0.0746, -0.1959]}
- **Markt + Ausfälle**: Merkmale: Fehlende (Diff.), L2=1; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0547, 0.0296, -0.1738], 2024: [-0.053, -0.0887, -0.2092]}
- **Markt + Fehlende (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0533, 0.0416, -0.1264], 2024: [-0.052, -0.0597, -0.1658]}
- **Markt + Fehlende + Fragliche (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.0492, 0.1156, 0.0484, -0.1318], 2024: [-0.0513, 0.0234, -0.0583, -0.1653]}
- **Markt + Fehlende gewichtet nach Minuten (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.2604, 0.0407, -0.1242], 2024: [-0.1579, -0.0561, -0.1563]}
- **Markt + Fehlende Stammspieler (Diff.) [Hinweis]**: L2=10 fest; Gewichte je Saison [b…, cH, cA]: {2023: [-0.2238, 0.0385, -0.1293], 2024: [-0.1217, -0.0528, -0.1591]}
