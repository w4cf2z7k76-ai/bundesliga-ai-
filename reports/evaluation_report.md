# Auswertung Basismodelle

Erstellt: 2026-12-13T19:33:52+00:00 (UTC) · Datenstand: `fec4b4d909f6`

Zeitliche Aufteilung: Training 2016/17–2018/19, Validierung 2019/20–2022/23, gesperrter Test 2023/24–2025/26. Parameter wurden nur auf der Validierung gewählt.

## Validierung (1224 Spiele)

| Modell | n | Log Loss | Brier | RPS | Accuracy |
|---|---|---|---|---|---|
| market-avg-closing (Referenz) | 1224 | 0.9836 | 0.5850 | 0.2019 | 0.518 |
| market-avg-prematch | 1224 | 0.9854 | 0.5865 | 0.2024 | 0.520 |
| market-pinnacle-prematch | 1224 | 0.9858 | 0.5866 | 0.2024 | 0.520 |
| elo+poisson-mean-v1 | 1224 | 0.9967 | 0.5949 | 0.2061 | 0.515 |
| poisson-v1(xi=0.001,win=730,l2=8) | 1224 | 0.9981 | 0.5959 | 0.2064 | 0.516 |
| elo-v1(k=20,h=100,r=0.1) | 1224 | 1.0017 | 0.5975 | 0.2074 | 0.510 |
| league-baseline-v1 | 1224 | 1.0712 | 0.6482 | 0.2322 | 0.441 |

## Test (918 Spiele)

| Modell | n | Log Loss | Brier | RPS | Accuracy |
|---|---|---|---|---|---|
| market-pinnacle-prematch | 762 | 0.9592 | 0.5691 | 0.1918 | 0.537 |
| market-avg-closing (Referenz) | 918 | 0.9613 | 0.5702 | 0.1921 | 0.553 |
| market-avg-prematch | 918 | 0.9634 | 0.5714 | 0.1925 | 0.537 |
| elo-v1(k=20,h=100,r=0.1) | 918 | 0.9895 | 0.5901 | 0.2010 | 0.517 |
| elo+poisson-mean-v1 | 918 | 0.9909 | 0.5903 | 0.2010 | 0.517 |
| poisson-v1(xi=0.001,win=730,l2=8) | 918 | 0.9984 | 0.5948 | 0.2028 | 0.516 |
| league-baseline-v1 | 918 | 1.0796 | 0.6541 | 0.2323 | 0.420 |

## Test: Log-Loss-Differenz zum Marktdurchschnitt (vor dem Spiel)

Positiv = schlechter als der Markt. 95-%-Intervall per Bootstrap über ganze Spielwochen.

| Modell | Differenz | 95-%-Intervall |
|---|---|---|
| market-avg-closing (Referenz) | -0.0021 | [-0.0062, +0.0017] |
| market-pinnacle-prematch | -0.0008 | [-0.0020, +0.0004] |
| elo-v1(k=20,h=100,r=0.1) | +0.0261 | [+0.0151, +0.0372] |
| elo+poisson-mean-v1 | +0.0275 | [+0.0187, +0.0371] |
| poisson-v1(xi=0.001,win=730,l2=8) | +0.0350 | [+0.0255, +0.0452] |
| league-baseline-v1 | +0.1161 | [+0.0903, +0.1399] |

## Test: Log Loss je Saison

| Modell | 2023/24 | 2024/25 | 2025/26 |
|---|---|---|---|
| league-baseline-v1 | 1.0750 | 1.0931 | 1.0706 |
| elo-v1(k=20,h=100,r=0.1) | 0.9852 | 1.0143 | 0.9691 |
| poisson-v1(xi=0.001,win=730,l2=8) | 0.9891 | 1.0246 | 0.9815 |
| market-avg-prematch | 0.9470 | 0.9900 | 0.9533 |
| market-pinnacle-prematch | 0.9455 | 0.9898 | 0.9245 |
| market-avg-closing (Referenz) | 0.9459 | 0.9870 | 0.9510 |
| elo+poisson-mean-v1 | 0.9842 | 1.0161 | 0.9724 |

## Kalibrierung (Test, alle drei Ausgänge gepoolt)

**elo-v1(k=20,h=100,r=0.1)**

| Bereich | n | vorhergesagt | beobachtet |
|---|---|---|---|
| [0.0, 0.2) | 489 | 0.146 | 0.149 |
| [0.2, 0.3) | 1131 | 0.256 | 0.263 |
| [0.3, 0.4) | 367 | 0.350 | 0.335 |
| [0.4, 0.5) | 285 | 0.449 | 0.432 |
| [0.5, 0.6) | 229 | 0.547 | 0.541 |
| [0.6, 0.7) | 147 | 0.643 | 0.653 |
| [0.7, 1.0) | 106 | 0.762 | 0.764 |

**poisson-v1(xi=0.001,win=730,l2=8)**

| Bereich | n | vorhergesagt | beobachtet |
|---|---|---|---|
| [0.0, 0.2) | 435 | 0.154 | 0.138 |
| [0.2, 0.3) | 1083 | 0.242 | 0.267 |
| [0.3, 0.4) | 415 | 0.349 | 0.320 |
| [0.4, 0.5) | 365 | 0.450 | 0.447 |
| [0.5, 0.6) | 239 | 0.544 | 0.481 |
| [0.6, 0.7) | 129 | 0.640 | 0.690 |
| [0.7, 1.0) | 88 | 0.761 | 0.784 |

**market-avg-prematch**

| Bereich | n | vorhergesagt | beobachtet |
|---|---|---|---|
| [0.0, 0.2) | 494 | 0.141 | 0.123 |
| [0.2, 0.3) | 1058 | 0.251 | 0.258 |
| [0.3, 0.4) | 421 | 0.349 | 0.321 |
| [0.4, 0.5) | 328 | 0.445 | 0.460 |
| [0.5, 0.6) | 198 | 0.548 | 0.566 |
| [0.6, 0.7) | 132 | 0.648 | 0.667 |
| [0.7, 1.0) | 123 | 0.779 | 0.797 |

## Parameterwahl (Validierung, Log Loss)

Elo gewählt: `elo-v1(k=20,h=100,r=0.1)`

- elo-v1(k=20,h=100,r=0.1): 1.0017
- elo-v1(k=20,h=80,r=0.1): 1.0018
- elo-v1(k=20,h=60,r=0.1): 1.0019
- elo-v1(k=15,h=60,r=0.1): 1.0020
- elo-v1(k=15,h=80,r=0.1): 1.0020

Poisson gewählt: `poisson-v1(xi=0.001,win=730,l2=8)`

- poisson-v1(xi=0.001,win=730,l2=8): 0.9981
- poisson-v1(xi=0.0005,win=730,l2=8): 0.9982
- poisson-v1(xi=0.001,win=730,l2=4): 0.9987
- poisson-v1(xi=0.002,win=730,l2=8): 0.9988
- poisson-v1(xi=0.002,win=730,l2=4): 0.9989
- poisson-v1(xi=0.0005,win=730,l2=4): 0.9990
- poisson-v1(xi=0.004,win=730,l2=4): 1.0013
- poisson-v1(xi=0.001,win=730,l2=1): 1.0021
- poisson-v1(xi=0.0005,win=730,l2=1): 1.0022
- poisson-v1(xi=0.004,win=730,l2=8): 1.0022
- poisson-v1(xi=0.002,win=730,l2=1): 1.0026
- poisson-v1(xi=0.004,win=730,l2=1): 1.0060

## Einordnung

- Die Marktquoten sind vor dem Spiel, aber zu einem nicht exakt bekannten Zeitpunkt erhoben (Football-Data: i. d. R. Freitag bzw. Dienstag vor dem Spieltag). Schlussquoten sind nur Referenz.
- Keine Tipico-Quoten in den Daten. Ein besseres Modell bedeutet keinen finanziellen Gewinn.
