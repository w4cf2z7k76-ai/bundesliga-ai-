# Auswertung Basismodelle

Erstellt: 2026-12-13T22:24:43+00:00 (UTC) · Datenstand: `d0359d3a8ca8`

Zeitliche Aufteilung: Training 2016/17–2018/19, Validierung 2019/20–2022/23, gesperrter Test 2023/24–2025/26. Parameter wurden nur auf der Validierung gewählt.

## Validierung (1224 Spiele)

| Modell | n | Log Loss | Brier | RPS | Accuracy |
|---|---|---|---|---|---|
| market-avg-closing (Referenz) | 1224 | 0.9836 | 0.5850 | 0.2019 | 0.518 |
| market-avg-prematch | 1224 | 0.9854 | 0.5865 | 0.2024 | 0.520 |
| market-pinnacle-prematch | 1224 | 0.9858 | 0.5866 | 0.2024 | 0.520 |
| elo+dc-mean-v2 | 1224 | 0.9954 | 0.5941 | 0.2058 | 0.523 |
| dixon-coles-v1 | 1224 | 0.9965 | 0.5952 | 0.2062 | 0.516 |
| poisson-v1(xi=0.001,win=730,l2=8) | 1224 | 0.9981 | 0.5959 | 0.2064 | 0.516 |
| elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0) | 1224 | 1.0004 | 0.5966 | 0.2069 | 0.514 |
| league-baseline-v1 | 1224 | 1.0712 | 0.6482 | 0.2322 | 0.441 |

## Test (918 Spiele)

| Modell | n | Log Loss | Brier | RPS | Accuracy |
|---|---|---|---|---|---|
| market-pinnacle-prematch | 762 | 0.9592 | 0.5691 | 0.1918 | 0.537 |
| market-avg-closing (Referenz) | 918 | 0.9613 | 0.5702 | 0.1921 | 0.553 |
| market-avg-prematch | 918 | 0.9634 | 0.5714 | 0.1925 | 0.537 |
| elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0) | 918 | 0.9850 | 0.5866 | 0.1995 | 0.529 |
| elo+dc-mean-v2 | 918 | 0.9871 | 0.5879 | 0.2001 | 0.521 |
| dixon-coles-v1 | 918 | 0.9950 | 0.5932 | 0.2025 | 0.516 |
| poisson-v1(xi=0.001,win=730,l2=8) | 918 | 0.9984 | 0.5948 | 0.2028 | 0.516 |
| league-baseline-v1 | 918 | 1.0796 | 0.6541 | 0.2323 | 0.420 |

## Test: Log-Loss-Differenz zum Marktdurchschnitt (vor dem Spiel)

Positiv = schlechter als der Markt. 95-%-Intervall per Bootstrap über ganze Spielwochen.

| Modell | Differenz | 95-%-Intervall |
|---|---|---|
| market-avg-closing (Referenz) | -0.0021 | [-0.0062, +0.0017] |
| market-pinnacle-prematch | -0.0008 | [-0.0020, +0.0004] |
| elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0) | +0.0216 | [+0.0092, +0.0332] |
| elo+dc-mean-v2 | +0.0237 | [+0.0142, +0.0336] |
| dixon-coles-v1 | +0.0316 | [+0.0222, +0.0419] |
| poisson-v1(xi=0.001,win=730,l2=8) | +0.0350 | [+0.0255, +0.0452] |
| league-baseline-v1 | +0.1161 | [+0.0903, +0.1399] |

## Test: Log Loss je Saison

| Modell | 2023/24 | 2024/25 | 2025/26 |
|---|---|---|---|
| league-baseline-v1 | 1.0750 | 1.0931 | 1.0706 |
| elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0) | 0.9817 | 1.0120 | 0.9614 |
| poisson-v1(xi=0.001,win=730,l2=8) | 0.9891 | 1.0246 | 0.9815 |
| market-avg-prematch | 0.9470 | 0.9900 | 0.9533 |
| market-pinnacle-prematch | 0.9455 | 0.9898 | 0.9245 |
| market-avg-closing (Referenz) | 0.9459 | 0.9870 | 0.9510 |
| dixon-coles-v1 | 0.9827 | 1.0226 | 0.9796 |
| elo+dc-mean-v2 | 0.9795 | 1.0141 | 0.9677 |

## Kalibrierung (Test, alle drei Ausgänge gepoolt)

**elo+dc-mean-v2**

| Bereich | n | vorhergesagt | beobachtet |
|---|---|---|---|
| [0.0, 0.2) | 425 | 0.148 | 0.139 |
| [0.2, 0.3) | 1156 | 0.255 | 0.259 |
| [0.3, 0.4) | 416 | 0.350 | 0.341 |
| [0.4, 0.5) | 319 | 0.449 | 0.436 |
| [0.5, 0.6) | 212 | 0.546 | 0.542 |
| [0.6, 0.7) | 140 | 0.641 | 0.679 |
| [0.7, 1.0) | 86 | 0.762 | 0.802 |

**elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0)**

| Bereich | n | vorhergesagt | beobachtet |
|---|---|---|---|
| [0.0, 0.2) | 491 | 0.144 | 0.145 |
| [0.2, 0.3) | 1126 | 0.256 | 0.262 |
| [0.3, 0.4) | 367 | 0.349 | 0.338 |
| [0.4, 0.5) | 298 | 0.449 | 0.463 |
| [0.5, 0.6) | 216 | 0.549 | 0.495 |
| [0.6, 0.7) | 150 | 0.647 | 0.667 |
| [0.7, 1.0) | 106 | 0.764 | 0.783 |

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

Elo gewählt: `elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0)`

- elo-v2(k=10,h=60,r=0.1,mov=1,kh=10,promo=0): 1.0004
- elo-v2(k=15,h=60,r=0.1,mov=0,kh=5,promo=0): 1.0004
- elo-v2(k=10,h=60,r=0.1,mov=1,kh=5,promo=0): 1.0005
- elo-v2(k=10,h=80,r=0.1,mov=1,kh=5,promo=0): 1.0006
- elo-v2(k=15,h=80,r=0.1,mov=0,kh=5,promo=0): 1.0007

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

## Tor-Prognose (Poisson, Test)

- Wahrscheinlichstes Ergebnis exakt getroffen: 11.2% (Vergleich: immer 1:1 tippen: 11.0%)
- Mittlere Abweichung der erwarteten Tore je Team: 0.99 (Ligamittel: 1.07)
- Über 2,5 Tore: vorhergesagt 60.7%, beobachtet 62.0%, Brier 0.229
