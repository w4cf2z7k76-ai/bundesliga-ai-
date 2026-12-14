"""Phase 3: Marktquoten als Eingabe des Modells (Stacking mit dem App-Modell).

Frage: Wird die Prognose besser, wenn das Modell die Marktquoten vor dem Spiel kennt und nur
noch lernt, wo es vom Markt abweichen sollte?

Leakage-Schutz:
- Eingabe sind nur die Vorab-Quoten (Football-Data „Avg“/„PS“, laut Quelle i. d. R. Freitag bzw.
  Dienstag vor dem Spieltag erhoben). Schlussquoten werden NICHT als Eingabe verwendet, nur als Referenz.
- Gewichte werden je Saison nur auf Vorsaisons gefittet (walk-forward), Einstellungen nur auf der
  Validierung (2019/20–2022/23) gewählt, der Test (2023/24–2025/26) wird einmal ausgewertet.

Regel: übernommen wird eine Variante nur, wenn sie auf der Validierung um mindestens 0,0005 Log Loss
UND im Test besser ist als der Marktdurchschnitt vor dem Spiel (das Mischmodell enthält den Markt,
ein Gewinn nur gegenüber dem App-Modell wäre daher keine eigene Leistung).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize
from scipy.special import logsumexp

from . import db, models
from . import evaluate as ev
from .cli import APP_MODEL, DB_PATH, LAST_COMPLETE, REPORTS, load_frame

FIRST = 2017                      # ab hier App-Prognosen als Trainingszeilen für die Mischung
VAL0 = ev.SPLITS["validation"][0]
MIN_GAIN = 0.0005


# ------------------------------------------------------------------ Marge entfernen
def market_power(odds: np.ndarray) -> np.ndarray:
    """Marge per Potenz-Methode: p_i = (1/o_i)^k mit Σ p_i = 1 (dämpft den Favoriten-Außenseiter-Effekt)."""
    out = np.full(odds.shape, np.nan)
    for i, o in enumerate(odds):
        if np.isnan(o).any():
            continue
        inv = 1.0 / o
        k = brentq(lambda k: (inv ** k).sum() - 1.0, 0.5, 2.0)
        out[i] = inv ** k
    return out


def with_fallback(primary: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    miss = np.isnan(primary).any(1)
    out = primary.copy()
    out[miss] = fallback[miss]
    return out


# ---------------------------------------------------------- App-Modell nachbauen
def app_model(df: pd.DataFrame, chosen: dict) -> np.ndarray:
    """Elo + Dixon-Coles wie in `cli evaluate`; ab 2019 identisch, 2017/18 zusätzlich als Trainingszeilen."""
    ep, pp = models.EloParams(**chosen["elo"]), models.PoissonParams(**chosen["poisson"])
    out = np.full((len(df), 3), np.nan)
    for first, seasons in [(FIRST, (FIRST, VAL0 - 1)), (VAL0, (VAL0, LAST_COMPLETE))]:
        elo = models.predict_elo(df, first, ep)
        _, lam = models.predict_poisson(df, first, pp, return_lambdas=True)
        dc, _ = models.predict_dixon_coles(df, lam, first)
        m = df["season"].between(*seasons).to_numpy()
        out[m] = ((elo + dc) / 2)[m]
    return out


# ------------------------------------------------------------------ Mischungen
def fit_loglinear(lm: np.ndarray, la: np.ndarray, y: np.ndarray, l2: float) -> np.ndarray:
    """logit_k = a·log p_markt,k + b·log p_app,k + c_k (c_Remis = 0). L2 zieht a→1, b→0, c→0."""

    def nll(t):
        a, b, cH, cA = t
        z = a * lm + b * la + np.array([cH, 0.0, cA])
        lp = z - logsumexp(z, axis=1, keepdims=True)
        return -lp[np.arange(len(y)), y].sum() + l2 * ((a - 1) ** 2 + b ** 2 + cH ** 2 + cA ** 2)

    return minimize(nll, [1.0, 0.0, 0.0, 0.0], method="L-BFGS-B").x


def loglinear_probs(lm, la, t) -> np.ndarray:
    a, b, cH, cA = t
    z = a * lm + b * la + np.array([cH, 0.0, cA])
    return np.exp(z - logsumexp(z, axis=1, keepdims=True))


def predict_stack(df, pm, pa, y, l2, first_pred=VAL0, fixed_app_weight: float | None = None):
    """Walk-forward: Gewichte je Saison nur aus Vorsaisons ≥ FIRST."""
    lm, la = np.log(np.clip(pm, 1e-9, 1)), np.log(np.clip(pa, 1e-9, 1))
    ok = ~np.isnan(pm).any(1) & ~np.isnan(pa).any(1)
    played = df["result"].notna().to_numpy()
    out, params = np.full(pm.shape, np.nan), {}
    for s in range(first_pred, int(df["season"].max()) + 1):
        tr = ok & played & df["season"].between(FIRST, s - 1).to_numpy()
        sm = ok & (df["season"] == s).to_numpy()
        if tr.sum() < 300 or not sm.any():
            continue
        t = fit_loglinear(lm[tr], la[tr], y[tr], l2)
        out[sm] = loglinear_probs(lm[sm], la[sm], t)
        params[s] = [round(float(v), 3) for v in t]
    return out, params


# ------------------------------------------------------------------ Ablauf
def run() -> dict:
    con = db.connect(DB_PATH)
    df = load_frame(con)
    df = df[df["season"] <= LAST_COMPLETE].reset_index(drop=True)
    y = np.nan_to_num(models.outcome_index(df["result"]).astype(float), nan=0).astype(int)
    val, test = ev.split_mask(df, "validation"), ev.split_mask(df, "test")
    chosen = json.loads((REPORTS / "evaluation_summary.json").read_text(encoding="utf-8"))["chosen"]

    avg = df[["avg_H", "avg_D", "avg_A"]].to_numpy()
    ps = df[["ps_H", "ps_D", "ps_A"]].to_numpy()
    P: dict[str, np.ndarray] = {}
    notes: dict[str, str] = {}
    grids: dict[str, list] = {}

    P["App-Modell (elo+dc-mean-v2)"] = pa = app_model(df, chosen)
    P["Markt Ø vorab (proportional)"] = pm = models.market_probs(avg)
    P["Markt Ø vorab (Potenz-Methode)"] = pm_pow = market_power(avg)
    P["Markt Pinnacle vorab, sonst Ø"] = pm_ps = with_fallback(models.market_probs(ps), pm)
    P["Markt Ø Schluss (nur Referenz)"] = models.market_probs(df[["avgc_H", "avgc_D", "avgc_A"]].to_numpy())

    def vll(p):
        m = val & ~np.isnan(p).any(1)
        return ev.metrics(p[m], y[m])["log_loss"]

    # 1) Lineare Mischung, festes Gewicht (auf Validierung gewählt)
    g = [(vll(w * pa + (1 - w) * pm), w) for w in [round(i * 0.05, 2) for i in range(11)]]
    grids["1 Lineare Mischung (Anteil App-Modell)"] = [(round(a, 4), b) for a, b in g]
    w_lin = min(g)[1]
    P["1 Lineare Mischung Markt + App"] = w_lin * pa + (1 - w_lin) * pm
    notes["1 Lineare Mischung Markt + App"] = f"Anteil App-Modell {w_lin:g}, Markt {1 - w_lin:g} (fest, auf Validierung gewählt)"

    # 2) Log-lineares Stacking, walk-forward gefittet; 3) dasselbe mit Pinnacle; 4) mit Potenz-Methode
    for key, name, mk in [("2", "2 Stacking Markt Ø + App", pm), ("3", "3 Stacking Pinnacle + App", pm_ps),
                          ("4", "4 Stacking Markt Ø (Potenz) + App", pm_pow)]:
        g = []
        for l2 in [0.0, 1.0, 10.0, 100.0]:
            pr, prm = predict_stack(df, mk, pa, y, l2)
            g.append((vll(pr), l2, pr, prm))
        grids[f"{key} {name[2:]} (L2)"] = [(round(a, 4), b) for a, b, *_ in g]
        best = min(g, key=lambda t: t[0])
        P[name] = best[2]
        notes[name] = (f"L2={best[1]:g}; Gewichte je Saison [Markt a, App b, Heim c_H, Gast c_A]: "
                       + ", ".join(f"{s}: {v}" for s, v in best[3].items()))

    # 5) Nur Markt nachkalibriert (Kontrolle: bringt das App-Modell überhaupt etwas?)
    g = []
    for l2 in [0.0, 1.0, 10.0, 100.0]:
        pr, prm = predict_stack(df, pm, np.full_like(pa, 1 / 3), y, l2)
        g.append((vll(pr), l2, pr, prm))
    best = min(g, key=lambda t: t[0])
    P["5 Markt Ø nachkalibriert (ohne App)"] = best[2]
    notes["5 Markt Ø nachkalibriert (ohne App)"] = f"L2={best[1]:g}; Kontrolle ohne App-Modell"

    # ---- Bewertung auf gemeinsamer Menge
    common = np.ones(len(df), bool)
    for n, p in P.items():
        if "Schluss" not in n:
            common &= ~np.isnan(p).any(1)
    week = pd.to_datetime(df["date"]).dt.strftime("%G-%V").to_numpy()
    mkt, app = "Markt Ø vorab (proportional)", "App-Modell (elo+dc-mean-v2)"
    res = {}
    for n, p in P.items():
        row = {}
        for split, mask in [("validation", val & common), ("test", test & common)]:
            m = mask & ~np.isnan(p).any(1)
            row[split] = ev.metrics(p[m], y[m])
            la_ = ev.per_match_scores(p[m], y[m])["log_loss"]
            for rn, key in [(mkt, "vs_market"), (app, "vs_app")]:
                lb = ev.per_match_scores(P[rn][m], y[m])["log_loss"]
                row[split][key] = ev.grouped_bootstrap_diff(la_, lb, week[m])
        if n[0].isdigit():
            better = row["validation"]["vs_market"][0] <= -MIN_GAIN and row["test"]["vs_market"][0] < 0
            row["verdict"] = "besser als Markt" if better else "kein messbarer Gewinn gegenüber Markt"
        res[n] = row
    out = {"results": res, "notes": notes, "grids": grids,
           "n": {"validation": int((val & common).sum()), "test": int((test & common).sum())},
           "adopted": [n for n, r in res.items() if r.get("verdict") == "besser als Markt"]}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "market_blend_summary.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    (REPORTS / "market_blend_report.md").write_text(report(out), encoding="utf-8")
    return out


def report(o: dict) -> str:
    f = lambda d: f"{d[0]:+.4f} [{d[1]:+.4f}, {d[2]:+.4f}]"  # noqa: E731
    L = ["# Phase 3: Marktquoten als Eingabe (Stacking)\n",
         f"Gemeinsame Spiele: Validierung {o['n']['validation']}, Test {o['n']['test']}. Log Loss, kleiner ist besser. "
         "Δ = Differenz mit 95-%-Intervall (Bootstrap über Spielwochen); negativ = besser.\n",
         "Eingabe sind nur Vorab-Quoten (vor dem Anpfiff bekannt). Schlussquoten dienen nur als Referenz. "
         "Gewichte werden je Saison nur auf Vorsaisons gefittet.\n",
         f"Regel: übernommen wird eine Variante nur, wenn sie auf der Validierung um mindestens {MIN_GAIN} "
         "und im Test ebenfalls besser ist als der Marktdurchschnitt vor dem Spiel.\n",
         "| Modell | Val Log Loss | Test Log Loss | Δ Val zum Markt | Δ Test zum Markt [95 %] | Δ Test zum App-Modell [95 %] | Ergebnis |",
         "|---|---|---|---|---|---|---|"]
    for n, r in o["results"].items():
        v, t = r["validation"], r["test"]
        L.append(f"| {n} | {v['log_loss']:.4f} | {t['log_loss']:.4f} | {v['vs_market'][0]:+.4f} | {f(t['vs_market'])} | "
                 f"{f(t['vs_app'])} | {r.get('verdict', 'Referenz')} |")
    L.append("\n## Gewählte Einstellungen\n")
    L += [f"- **{k}**: {v}" for k, v in o["notes"].items()]
    L.append("\n## Raster (Validierung)\n")
    L += [f"- {k}: {v}" for k, v in o["grids"].items()]
    L += ["\n## Ergebnis\n",
          ("Übernommen: " + ", ".join(o["adopted"])) if o["adopted"] else
          "Keine Variante ist auf Validierung und Test messbar besser als der Markt allein. Nichts wird übernommen.",
          "\n## Spiele ohne Marktquoten\n",
          "Liegen für ein kommendes Spiel (noch) keine Vorab-Quoten vor, kann ein Mischmodell nicht rechnen. "
          "Dann gilt das reine App-Modell (elo+dc-mean-v2) als Rückfall, deutlich gekennzeichnet, ohne Marktvergleich."]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    run()
    print((REPORTS / "market_blend_report.md").read_text(encoding="utf-8"))
