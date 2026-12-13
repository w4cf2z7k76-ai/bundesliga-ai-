"""Phase 2: fünf Verbesserungsideen, jede einzeln gegen das bisherige Modell getestet.

Ablauf je Idee: Parameter NUR auf der Validierung (2019/20–2022/23) wählen, dann einmal auf dem
gesperrten Test (2023/24–2025/26) prüfen. Übernommen wird nur, was auf beiden besser ist.
"""
from __future__ import annotations

import itertools
import json

import numpy as np
import pandas as pd

from . import db, models
from . import evaluate as ev
from .cli import DB_PATH, LAST_COMPLETE, REPORTS, load_bl2, load_frame

FIRST = 2017            # erste Saison mit Vorhersagen (Merkmale für das Lernmodell brauchen Vorlauf)
VAL0 = ev.SPLITS["validation"][0]

BASE_ELO = models.EloParams(k=20, home_adv=100, regress=0.1)
BASE_POI = models.PoissonParams(xi=0.001, l2=8.0)


def form_and_rest(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Punkteschnitt der letzten 5 Spiele (Heim − Gast) und Ruhetage-Differenz (gedeckelt), nur Vergangenheit."""
    hist: dict[str, list] = {}
    last: dict[str, np.datetime64] = {}
    form = np.full(len(df), np.nan)
    rest = np.full(len(df), np.nan)
    for _, g in df.groupby("date", sort=True):
        for i, h, a in zip(g.index, g["home"], g["away"]):
            fh, fa = hist.get(h, [])[-5:], hist.get(a, [])[-5:]
            if len(fh) >= 3 and len(fa) >= 3:
                form[i] = np.mean(fh) - np.mean(fa)
            if h in last and a in last:
                d = g.loc[i, "date"]
                rh = min(int((d - last[h]) / np.timedelta64(1, "D")), 14)
                ra = min(int((d - last[a]) / np.timedelta64(1, "D")), 14)
                rest[i] = rh - ra
        for i, h, a, r, d in zip(g.index, g["home"], g["away"], g["result"], g["date"]):
            if pd.isna(r):
                continue
            hist.setdefault(h, []).append(3 if r == "H" else 1 if r == "D" else 0)
            hist.setdefault(a, []).append(3 if r == "A" else 1 if r == "D" else 0)
            last[h] = last[a] = d
    return form, rest


def predict_learned(df: pd.DataFrame, X: np.ndarray, first_season: int, l2: float) -> np.ndarray:
    y = models.outcome_index(df["result"])
    out = np.full((len(df), 3), np.nan)
    ok = ~np.isnan(X).any(1)
    for s in sorted(df["season"].unique()):
        if s < first_season:
            continue
        tr = ok & (df["season"] < s).to_numpy() & df["result"].notna().to_numpy()
        if tr.sum() < 400:
            continue
        m = models.fit_ordered_logit_multi(X[tr], y[tr].astype(int), l2)
        sm = ok & (df["season"] == s).to_numpy()
        out[sm] = models.ordered_logit_multi_probs(X[sm], m)
    return out


def run() -> dict:
    con = db.connect(DB_PATH)
    df = load_frame(con)
    df = df[df["season"] <= LAST_COMPLETE].reset_index(drop=True)
    d2 = load_bl2(con)
    d2 = d2[d2["season"] <= LAST_COMPLETE].reset_index(drop=True)
    y = models.outcome_index(df["result"]).astype(int)
    val, test = ev.split_mask(df, "validation"), ev.split_mask(df, "test")
    promo = models.promotion_strength(d2)

    P: dict[str, np.ndarray] = {}
    notes: dict[str, str] = {}
    grids: dict[str, list] = {}

    def vll(p):
        m = val & ~np.isnan(p).any(1)
        return ev.metrics(p[m], y[m])["log_loss"]

    # ---- Ausgangslage
    P["Elo (bisher)"], elo_diff0 = models.predict_elo(df, FIRST, BASE_ELO, return_diff=True)
    P["Poisson (bisher)"], lam0 = models.predict_poisson(df, FIRST, BASE_POI, return_lambdas=True)
    P["Elo + Poisson (bisher, in der App)"] = (P["Elo (bisher)"] + P["Poisson (bisher)"]) / 2
    P["Markt Ø vorab"] = models.market_probs(df[["avg_H", "avg_D", "avg_A"]].to_numpy())

    # ---- 1) Torschüsse ("xG light")
    print("1) Schüsse …")
    g = []
    for sw in [0.1, 0.25, 0.5, 0.75]:
        p = models.PoissonParams(xi=BASE_POI.xi, l2=BASE_POI.l2, shot_weight=sw)
        pr, lam = models.predict_poisson(df, FIRST, p, return_lambdas=True)
        g.append((vll(pr), sw, pr, lam))
    grids["1 Schüsse (Anteil)"] = [(round(a, 4), b) for a, b, *_ in g]
    best = min(g, key=lambda t: t[0])
    P["1 Poisson mit Schüssen"], lam_shot = best[2], best[3]
    notes["1 Poisson mit Schüssen"] = f"Anteil Schüsse aufs Tor an der Zielgröße: {best[1]:g}"

    # ---- 2) Aufsteiger über 2. Liga
    print("2) Aufsteiger …")
    g = []
    for pb in [25, 50, 75, 100]:
        p = models.EloParams(k=BASE_ELO.k, home_adv=BASE_ELO.home_adv, regress=BASE_ELO.regress, promo=pb)
        g.append((vll(models.predict_elo(df, FIRST, p, promo_z=promo)), pb))
    grids["2a Elo Aufsteiger-Bonus"] = [(round(a, 4), b) for a, b in g]
    pb = min(g)[1]
    P["2a Elo mit 2.-Liga-Stärke"] = models.predict_elo(df, FIRST, models.EloParams(
        k=BASE_ELO.k, home_adv=BASE_ELO.home_adv, regress=BASE_ELO.regress, promo=pb), promo_z=promo)
    notes["2a Elo mit 2.-Liga-Stärke"] = f"+{pb} Elo je Standardabweichung Punkteschnitt"
    p2 = models.PoissonParams(xi=BASE_POI.xi, l2=BASE_POI.l2, use_bl2=True)
    P["2b Poisson mit 2. Liga trainiert"], lam_bl2 = models.predict_poisson(df, FIRST, p2, return_lambdas=True, d2=d2)

    # ---- 3) Dixon-Coles
    print("3) Dixon-Coles …")
    P["3 Dixon-Coles"], rhos = models.predict_dixon_coles(df, lam0, FIRST + 1)
    notes["3 Dixon-Coles"] = "ρ je Saison: " + ", ".join(f"{s}: {r:+.3f}" for s, r in rhos.items())

    # ---- 4) Elo mit Tordifferenz und eigenem Heimvorteil
    print("4) Elo-Varianten …")
    g = []
    for k, mov, kh in itertools.product([5, 7.5, 10, 15, 20], [False, True], [0.0, 2.0, 5.0, 10.0]):
        if not mov and not kh:
            continue
        p = models.EloParams(k=k, home_adv=BASE_ELO.home_adv, regress=BASE_ELO.regress, mov=mov, k_home=kh)
        g.append((vll(models.predict_elo(df, FIRST, p)), p))
    grids["4 Elo Tordifferenz/Heimvorteil"] = [(round(a, 4), b.version) for a, b in g]
    elo4 = min(g, key=lambda t: t[0])[1]
    P["4 Elo mit Tordifferenz"], elo_diff4 = models.predict_elo(df, FIRST, elo4, return_diff=True)
    notes["4 Elo mit Tordifferenz"] = elo4.version

    # ---- 5) Gelernte Kombination
    print("5) Gelernte Kombination …")
    form, rest = form_and_rest(df)
    feats = {
        "Elo": elo_diff4,
        "Poisson": np.log(lam0[:, 0] / lam0[:, 1]),
        "Schüsse": np.log(lam_shot[:, 0] / lam_shot[:, 1]),
        "Form": form,
        "Ruhetage": rest,
    }
    _, lam_sot = models.predict_poisson(df, FIRST, models.PoissonParams(xi=BASE_POI.xi, l2=BASE_POI.l2, shot_weight=1.0),
                                        return_lambdas=True)
    feats["nur Schüsse aufs Tor"] = np.log(lam_sot[:, 0] / lam_sot[:, 1])
    sets = {"Elo+Poisson": ["Elo", "Poisson"],
            "+Schüsse": ["Elo", "Poisson", "Schüsse"],
            "+nur Schüsse aufs Tor": ["Elo", "Poisson", "nur Schüsse aufs Tor"],
            "+Schüsse+Form+Ruhetage": ["Elo", "Poisson", "Schüsse", "Form", "Ruhetage"],
            "alle": list(feats)}
    g = []
    for (sn, cols), l2 in itertools.product(sets.items(), [0.1, 1.0, 10.0, 100.0]):
        X = np.column_stack([feats[c] for c in cols])
        pr = predict_learned(df, X, VAL0, l2)
        g.append((vll(pr), sn, l2, pr, cols))
    grids["5 Kombination (Merkmale, L2)"] = [(round(a, 4), b, c) for a, b, c, *_ in g]
    best5 = min(g, key=lambda t: t[0])
    P["5 Gelernte Kombination"] = best5[3]
    X = np.column_stack([feats[c] for c in best5[4]])
    tr = ~np.isnan(X).any(1) & df["result"].notna().to_numpy()
    mfull = models.fit_ordered_logit_multi(X[tr], y[tr], best5[2])
    notes["5 Gelernte Kombination"] = f"Merkmale {best5[1]}, L2={best5[2]:g}; Gewichte (standardisiert): " + ", ".join(
        f"{n} {w:+.2f}" for n, w in zip(best5[4], mfull["b"]))

    # ---- Kandidaten für das App-Modell: Mischungen der Gewinner
    P["Mix: Elo neu + Dixon-Coles"] = (P["4 Elo mit Tordifferenz"] + P["3 Dixon-Coles"]) / 2
    P["Mix: Elo neu + Poisson"] = (P["4 Elo mit Tordifferenz"] + P["Poisson (bisher)"]) / 2

    # ---- Bewertung auf gemeinsamer Menge
    names = list(P)
    common = np.ones(len(df), bool)
    for n in names:
        common &= ~np.isnan(P[n]).any(1)
    week = pd.to_datetime(df["date"]).dt.strftime("%G-%V").to_numpy()
    ref_name = "Elo (bisher)"
    app_name = "Elo + Poisson (bisher, in der App)"
    counterpart = {"1 Poisson mit Schüssen": "Poisson (bisher)", "2a Elo mit 2.-Liga-Stärke": "Elo (bisher)",
                   "2b Poisson mit 2. Liga trainiert": "Poisson (bisher)", "3 Dixon-Coles": "Poisson (bisher)",
                   "4 Elo mit Tordifferenz": "Elo (bisher)", "5 Gelernte Kombination": app_name,
                   "Mix: Elo neu + Dixon-Coles": app_name, "Mix: Elo neu + Poisson": app_name}
    res = {}
    for n in names:
        row = {}
        for split, mask in [("validation", val & common), ("test", test & common)]:
            row[split] = ev.metrics(P[n][mask], y[mask])
            la = ev.per_match_scores(P[n][mask], y[mask])["log_loss"]
            for rn, key in [(ref_name, "vs_elo"), (app_name, "vs_app")]:
                lb = ev.per_match_scores(P[rn][mask], y[mask])["log_loss"]
                row[split][key] = ev.grouped_bootstrap_diff(la, lb, week[mask])
            if n in counterpart:
                lb = ev.per_match_scores(P[counterpart[n]][mask], y[mask])["log_loss"]
                row[split]["vs_base"] = ev.grouped_bootstrap_diff(la, lb, week[mask])
        if n in counterpart:
            row["baseline"] = counterpart[n]
            # mindestens 0,0005 besser auf der Validierung, und im Test nicht schlechter
            better = row["validation"]["vs_base"][0] < -0.0005 and row["test"]["vs_base"][0] < 0
            row["verdict"] = "besser" if better else "kein messbarer Gewinn"
        res[n] = row
    out = {"results": res, "notes": notes, "grids": grids,
           "n": {"validation": int((val & common).sum()), "test": int((test & common).sum())},
           "chosen": {"shot_weight": best[1], "promo": pb, "elo4": vars(elo4), "l2": best5[1], "rhos": rhos}}
    (REPORTS / "experiments_summary.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    (REPORTS / "experiments_report.md").write_text(report(out), encoding="utf-8")
    return out


def report(o: dict) -> str:
    L = ["# Phase 2: Verbesserungsversuche\n",
         f"Gemeinsame Spiele: Validierung {o['n']['validation']}, Test {o['n']['test']}. "
         "Log Loss, kleiner ist besser. Δ = Differenz zum Vergleichsmodell mit 95-%-Intervall "
         "(Bootstrap über Spielwochen); negativ = besser.\n",
         "Regel: übernommen wird eine Idee nur, wenn sie auf der Validierung um mindestens 0,0005 und im Test ebenfalls besser ist als ihr Gegenstück.\n",
         "| Modell | Val Log Loss | Test Log Loss | Gegenstück | Δ Val | Δ Test [95 %] | Ergebnis |",
         "|---|---|---|---|---|---|---|"]
    f = lambda d: f"{d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}]"
    for n, r in o["results"].items():
        v, t = r["validation"], r["test"]
        if "baseline" in r:
            L.append(f"| {n} | {v['log_loss']:.4f} | {t['log_loss']:.4f} | {r['baseline']} | {v['vs_base'][0]:+.4f} | "
                     f"{f(t['vs_base'])} | {r['verdict']} |")
        else:
            L.append(f"| {n} | {v['log_loss']:.4f} | {t['log_loss']:.4f} | – | – | – | Referenz |")
    L.append("\n## Gewählte Einstellungen (nur auf Validierung)\n")
    L += [f"- **{k}**: {v}" for k, v in o["notes"].items()]
    L.append("\n## Raster (Validierung)\n")
    L += [f"- {k}: {v}" for k, v in o["grids"].items()]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    o = run()
    print(open(REPORTS / "experiments_report.md").read())
