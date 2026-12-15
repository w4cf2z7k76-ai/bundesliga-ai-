# Phase 3: Marktquoten als Eingabe (Stacking)

Gemeinsame Spiele: Validierung 1224, Test 918. Log Loss, kleiner ist besser. Δ = Differenz mit 95-%-Intervall (Bootstrap über Spielwochen); negativ = besser.

Eingabe sind nur Vorab-Quoten (vor dem Anpfiff bekannt). Schlussquoten dienen nur als Referenz. Gewichte werden je Saison nur auf Vorsaisons gefittet.

Regel: übernommen wird eine Variante nur, wenn sie auf der Validierung um mindestens 0.0005 und im Test ebenfalls besser ist als der Marktdurchschnitt vor dem Spiel.

| Modell | Val Log Loss | Test Log Loss | Δ Val zum Markt | Δ Test zum Markt [95 %] | Δ Test zum App-Modell [95 %] | Ergebnis |
|---|---|---|---|---|---|---|
| App-Modell (elo+dc-mean-v2) | 0.9954 | 0.9871 | +0.0100 | +0.0237 [+0.0142, +0.0336] | +0.0000 [+0.0000, +0.0000] | Referenz |
| Markt Ø vorab (proportional) | 0.9854 | 0.9634 | +0.0000 | +0.0000 [+0.0000, +0.0000] | -0.0237 [-0.0336, -0.0142] | Referenz |
| Markt Ø vorab (Potenz-Methode) | 0.9865 | 0.9631 | +0.0011 | -0.0003 [-0.0026, +0.0023] | -0.0240 [-0.0347, -0.0138] | Referenz |
| Markt Pinnacle vorab, sonst Ø | 0.9858 | 0.9628 | +0.0003 | -0.0007 [-0.0016, +0.0003] | -0.0243 [-0.0344, -0.0149] | Referenz |
| Markt Ø Schluss (nur Referenz) | 0.9836 | 0.9613 | -0.0019 | -0.0021 [-0.0062, +0.0017] | -0.0258 [-0.0374, -0.0145] | Referenz |
| 1 Lineare Mischung Markt + App | 0.9854 | 0.9641 | -0.0000 | +0.0006 [+0.0002, +0.0011] | -0.0230 [-0.0325, -0.0141] | kein messbarer Gewinn gegenüber Markt |
| 2 Stacking Markt Ø + App | 0.9861 | 0.9639 | +0.0007 | +0.0004 [-0.0008, +0.0018] | -0.0232 [-0.0333, -0.0136] | kein messbarer Gewinn gegenüber Markt |
| 3 Stacking Pinnacle + App | 0.9864 | 0.9633 | +0.0009 | -0.0001 [-0.0019, +0.0016] | -0.0238 [-0.0339, -0.0140] | kein messbarer Gewinn gegenüber Markt |
| 4 Stacking Markt Ø (Potenz) + App | 0.9864 | 0.9634 | +0.0010 | -0.0000 [-0.0016, +0.0016] | -0.0237 [-0.0341, -0.0137] | kein messbarer Gewinn gegenüber Markt |
| 5 Markt Ø nachkalibriert (ohne App) | 0.9858 | 0.9638 | +0.0004 | +0.0004 [-0.0009, +0.0018] | -0.0233 [-0.0331, -0.0139] | kein messbarer Gewinn gegenüber Markt |

## Gewählte Einstellungen

- **1 Lineare Mischung Markt + App**: Anteil App-Modell 0.05, Markt 0.95 (fest, auf Validierung gewählt)
- **2 Stacking Markt Ø + App**: L2=100; Gewichte je Saison [Markt a, App b, Heim c_H, Gast c_A]: 2019: [1.01, -0.003, 0.001, -0.004], 2020: [1.011, -0.012, -0.03, 0.038], 2021: [1.01, -0.027, -0.025, 0.007], 2022: [1.002, -0.04, -0.002, -0.011], 2023: [0.992, -0.026, 0.009, -0.028], 2024: [1.013, -0.03, -0.011, -0.045], 2025: [1.021, -0.04, -0.036, -0.027]
- **3 Stacking Pinnacle + App**: L2=100; Gewichte je Saison [Markt a, App b, Heim c_H, Gast c_A]: 2019: [1.006, -0.006, -0.001, -0.002], 2020: [1.005, -0.015, -0.031, 0.041], 2021: [1.003, -0.032, -0.026, 0.009], 2022: [0.994, -0.044, -0.001, -0.007], 2023: [0.984, -0.03, 0.011, -0.023], 2024: [1.006, -0.034, -0.01, -0.041], 2025: [1.014, -0.045, -0.035, -0.023]
- **4 Stacking Markt Ø (Potenz) + App**: L2=100; Gewichte je Saison [Markt a, App b, Heim c_H, Gast c_A]: 2019: [0.996, -0.013, -0.003, -0.004], 2020: [0.989, -0.027, -0.035, 0.037], 2021: [0.985, -0.044, -0.029, 0.006], 2022: [0.976, -0.058, -0.005, -0.012], 2023: [0.964, -0.044, 0.006, -0.029], 2024: [0.983, -0.049, -0.014, -0.046], 2025: [0.99, -0.06, -0.039, -0.028]
- **5 Markt Ø nachkalibriert (ohne App)**: L2=100; Kontrolle ohne App-Modell

## Raster (Validierung)

- 1 Lineare Mischung (Anteil App-Modell): [(0.9854, 0.0), (0.9854, 0.05), (0.9854, 0.1), (0.9855, 0.15), (0.9856, 0.2), (0.9858, 0.25), (0.9861, 0.3), (0.9864, 0.35), (0.9867, 0.4), (0.9872, 0.45), (0.9877, 0.5)]
- 2 Stacking Markt Ø + App (L2): [(0.9903, 0.0), (0.9883, 1.0), (0.9872, 10.0), (0.9861, 100.0)]
- 3 Stacking Pinnacle + App (L2): [(0.9906, 0.0), (0.9886, 1.0), (0.9874, 10.0), (0.9864, 100.0)]
- 4 Stacking Markt Ø (Potenz) + App (L2): [(0.9899, 0.0), (0.9884, 1.0), (0.9873, 10.0), (0.9864, 100.0)]

## Ergebnis

Keine Variante ist auf Validierung und Test messbar besser als der Markt allein. Nichts wird übernommen.

## Spiele ohne Marktquoten

Liegen für ein kommendes Spiel (noch) keine Vorab-Quoten vor, kann ein Mischmodell nicht rechnen. Dann gilt das reine App-Modell (elo+dc-mean-v2) als Rückfall, deutlich gekennzeichnet, ohne Marktvergleich.
