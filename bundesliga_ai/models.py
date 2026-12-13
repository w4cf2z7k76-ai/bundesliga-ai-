"""Basismodelle für 1X2-Wahrscheinlichkeiten.

Alle Modelle arbeiten streng zeitlich ("walk-forward"): Für ein Spiel am Tag d
werden nur Spiele mit Datum < d verwendet. Spiele am selben Tag sehen sich
gegenseitig nicht. Die Vereinszusammensetzung einer Saison gilt als vor
Saisonbeginn bekannt (Spielplan).

Rückgabe jeder predict-Funktion: Array (n, 3) mit p_home, p_draw, p_away;
NaN für Spiele, die nicht prognostiziert wurden.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import poisson

OUTCOMES = ("H", "D", "A")


def outcome_index(results: pd.Series) -> np.ndarray:
    return results.map({"H": 0, "D": 1, "A": 2}).to_numpy()


# ------------------------------------------------------------------ Markt
def market_probs(odds: np.ndarray) -> np.ndarray:
    """Dezimalquoten (n,3) -> proportional normierte implizite Wahrscheinlichkeiten."""
    inv = 1.0 / odds
    return inv / inv.sum(axis=1, keepdims=True)


# ------------------------------------------------------------ Liga-Baseline
def predict_league_baseline(df: pd.DataFrame, first_season: int) -> np.ndarray:
    """Heim-/Remis-/Auswärtshäufigkeit aller Spiele vorheriger Saisons."""
    out = np.full((len(df), 3), np.nan)
    y = outcome_index(df["result"])
    for s in sorted(df["season"].unique()):
        if s < first_season:
            continue
        train = (df["season"] < s).to_numpy() & ~np.isnan(y.astype(float))
        if train.sum() == 0:
            continue
        freq = np.bincount(y[train].astype(int), minlength=3) / train.sum()
        out[(df["season"] == s).to_numpy()] = freq
    return out


# --------------------------------------------------------- geordnetes Logit
def fit_ordered_logit(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """P(Heim)=σ(b·x−c1), P(Gast)=1−σ(b·x−c2) mit c1>c2. y: 0=H,1=D,2=A."""

    def nll(p):
        b, c2, logd = p
        c1 = c2 + np.exp(logd)
        ph = expit(b * x - c1)
        pha = expit(b * x - c2)          # P(H oder D)
        probs = np.stack([ph, pha - ph, 1 - pha], 1)
        return -np.log(np.clip(probs[np.arange(len(y)), y], 1e-12, None)).sum()

    r = minimize(nll, x0=[1.0, -0.6, np.log(1.0)], method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-6, "maxiter": 4000})
    b, c2, logd = r.x
    return b, c2 + np.exp(logd), c2


def ordered_logit_probs(x: np.ndarray, b: float, c1: float, c2: float) -> np.ndarray:
    ph = expit(b * x - c1)
    pha = expit(b * x - c2)
    return np.stack([ph, pha - ph, 1 - pha], 1)


def fit_ordered_logit_multi(X: np.ndarray, y: np.ndarray, l2: float = 1.0):
    """Geordnetes Logit mit mehreren Merkmalen (standardisiert), L2 auf den Gewichten."""
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    k = Z.shape[1]

    def nll(p):
        b, c2, logd = p[:k], p[k], p[k + 1]
        c1 = c2 + np.exp(logd)
        eta = Z @ b
        ph, pha = expit(eta - c1), expit(eta - c2)
        probs = np.clip(np.stack([ph, pha - ph, 1 - pha], 1)[np.arange(len(y)), y], 1e-12, None)
        return -np.log(probs).sum() + l2 * b @ b

    r = minimize(nll, np.r_[np.zeros(k), -0.6, 0.0], method="L-BFGS-B")
    b, c2, logd = r.x[:k], r.x[k], r.x[k + 1]
    return {"mu": mu, "sd": sd, "b": b, "c1": c2 + np.exp(logd), "c2": c2}


def ordered_logit_multi_probs(X: np.ndarray, m: dict) -> np.ndarray:
    eta = ((X - m["mu"]) / m["sd"]) @ m["b"]
    ph, pha = expit(eta - m["c1"]), expit(eta - m["c2"])
    return np.stack([ph, pha - ph, 1 - pha], 1)


# -------------------------------------------------------------------- Elo
@dataclass
class EloParams:
    k: float = 20.0
    home_adv: float = 60.0      # Elo-Punkte
    regress: float = 0.25       # Rückführung zum Mittel zwischen Saisons
    init: float = 1500.0
    mov: bool = False           # Tordifferenz gewichtet das Update (ln(|Δ|+1)+1)
    k_home: float = 0.0         # Lernrate des teamspezifischen Heimvorteils (0 = aus)
    promo: float = 0.0          # Aufsteiger: Elo-Punkte je Std.-Abw. Punkteschnitt in der 2. Liga

    @property
    def version(self) -> str:
        base = f"k={self.k:g},h={self.home_adv:g},r={self.regress:g}"
        if not (self.mov or self.k_home or self.promo):
            return f"elo-v1({base})"
        return f"elo-v2({base},mov={int(self.mov)},kh={self.k_home:g},promo={self.promo:g})"


def elo_ratings_walkforward(df: pd.DataFrame, p: EloParams, promo_z: dict | None = None) -> np.ndarray:
    """Elo-Differenz (Heim + Heimvorteil − Gast) / 400 vor jedem Spiel.

    promo_z: {(saison, team): z-Wert des Punkteschnitts in der 2. Liga der Vorsaison}.
    """
    ratings: dict[str, float] = {}
    home_extra: dict[str, float] = {}
    diff = np.full(len(df), np.nan)
    prev_teams: set[str] = set()
    for s, sdf in df.groupby("season", sort=True):
        teams_now = set(sdf["home"]) | set(sdf["away"])
        if ratings:
            mean = np.mean([ratings[t] for t in prev_teams])
            for t in prev_teams:
                ratings[t] = mean + (ratings[t] - mean) * (1 - p.regress)
            relegated = prev_teams - teams_now
            newcomer = np.mean([ratings[t] for t in relegated]) if relegated else mean - 100
            for t in teams_now - prev_teams:
                ratings[t] = newcomer if t not in ratings else min(ratings[t], newcomer)
                if promo_z and p.promo:
                    ratings[t] += p.promo * promo_z.get((s, t), 0.0)
        else:
            for t in teams_now:
                ratings[t] = p.init
        prev_teams = teams_now
        for _, ddf in sdf.groupby("date", sort=True):
            idx = ddf.index.to_numpy()
            rh = np.array([ratings[t] + home_extra.get(t, 0.0) for t in ddf["home"]])
            ra = np.array([ratings[t] for t in ddf["away"]])
            diff[idx] = (rh + p.home_adv - ra) / 400.0
            for i, h, a, hg, ag in zip(idx, ddf["home"], ddf["away"], ddf["hg"], ddf["ag"]):
                if pd.isna(hg):
                    continue
                e = 1 / (1 + 10 ** (-diff[i]))
                sc = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
                mult = (np.log(abs(hg - ag) + 1) + 1) if p.mov else 1.0
                ratings[h] += p.k * mult * (sc - e)
                ratings[a] -= p.k * mult * (sc - e)
                if p.k_home:
                    home_extra[h] = home_extra.get(h, 0.0) + p.k_home * (sc - e)
    return diff


def predict_elo(df: pd.DataFrame, first_season: int, p: EloParams, burn_in_seasons: int = 1,
                promo_z: dict | None = None, return_diff: bool = False):
    """Elo-Differenz -> 1X2 über geordnetes Logit, je Saison auf allen Vorsaisons gefittet."""
    diff = elo_ratings_walkforward(df, p, promo_z)
    y = outcome_index(df["result"])
    out = np.full((len(df), 3), np.nan)
    seasons = sorted(df["season"].unique())
    usable_from = seasons[0] + burn_in_seasons
    for s in seasons:
        if s < first_season:
            continue
        tr = ((df["season"] >= usable_from) & (df["season"] < s) & df["result"].notna()).to_numpy()
        if tr.sum() < 200:
            continue
        b, c1, c2 = fit_ordered_logit(diff[tr], y[tr].astype(int))
        m = (df["season"] == s).to_numpy()
        out[m] = ordered_logit_probs(diff[m], b, c1, c2)
    return (out, diff) if return_diff else out


def promotion_strength(d2: pd.DataFrame) -> dict:
    """z-Wert des Punkteschnitts jedes Zweitligisten, gültig für die Folgesaison."""
    out = {}
    for s, g in d2[d2["result"].notna()].groupby("season"):
        pts = {}
        for h, a, r in zip(g["home"], g["away"], g["result"]):
            pts.setdefault(h, []).append(3 if r == "H" else 1 if r == "D" else 0)
            pts.setdefault(a, []).append(3 if r == "A" else 1 if r == "D" else 0)
        ppg = pd.Series({t: np.mean(v) for t, v in pts.items()})
        z = (ppg - ppg.mean()) / ppg.std()
        out.update({(s + 1, t): float(v) for t, v in z.items()})
    return out


# ---------------------------------------------------------------- Poisson
@dataclass
class PoissonParams:
    xi: float = 0.002          # Zerfall pro Tag (Halbwertszeit = ln2/xi)
    window_days: int = 730
    l2: float = 2.0            # Shrinkage der Team-Parameter Richtung Liga-Mittel
    max_goals: int = 10
    shot_weight: float = 0.0   # Anteil der Zielgröße aus Torschüssen aufs Tor ("xG light")
    use_bl2: bool = False      # Spiele der 2. Bundesliga mittrainieren (eigener Liga-Abschlag)

    @property
    def version(self) -> str:
        base = f"xi={self.xi:g},win={self.window_days},l2={self.l2:g}"
        if not (self.shot_weight or self.use_bl2):
            return f"poisson-v1({base})"
        return f"poisson-v2({base},sw={self.shot_weight:g},bl2={int(self.use_bl2)})"


def blended_goals(df: pd.DataFrame, shot_weight: float) -> tuple[np.ndarray, np.ndarray]:
    """Zielgröße: (1−w)·Tore + w·c·Schüsse aufs Tor, c = Tore je Schuss aufs Tor (Saison-Mittel davor)."""
    hg, ag = df["hg"].to_numpy(float), df["ag"].to_numpy(float)
    if not shot_weight or "hst" not in df:
        return hg, ag
    hst, ast = df["hst"].to_numpy(float), df["ast"].to_numpy(float)
    ok = ~np.isnan(hst) & ~np.isnan(ast) & ~np.isnan(hg)
    season = df["season"].to_numpy()
    c = np.full(len(df), 0.30)              # Startwert, bis eine Vorsaison existiert
    for s in np.unique(season):             # nur Vorsaisons -> kein Blick in die Zukunft
        prev = ok & (season < s)
        if prev.any():
            c[season == s] = (hg[prev].sum() + ag[prev].sum()) / max(hst[prev].sum() + ast[prev].sum(), 1)
    th = np.where(ok, (1 - shot_weight) * hg + shot_weight * c * hst, hg)
    ta = np.where(ok, (1 - shot_weight) * ag + shot_weight * c * ast, ag)
    return th, ta


def fit_poisson(hi, ai, hg, ag, w, n_teams, l2, lg=None):
    """Gewichtete MLE: log λ_H = μ + h + att_H − def_A ; log λ_A = μ + att_A − def_H.

    lg (optional): 1 für Spiele der 2. Liga. Dort wirkt ein eigener Abschlag δ auf das Torniveau,
    die Teamstärken sind über Auf- und Absteiger mit der Bundesliga verbunden.
    """
    off = 0 if lg is None else 1
    lgv = np.zeros(len(hi)) if lg is None else lg

    def f(theta):
        mu, h = theta[0], theta[1]
        dl = theta[2] if off else 0.0
        att, dfn = theta[2 + off:2 + off + n_teams], theta[2 + off + n_teams:]
        lh = np.exp(mu + h + dl * lgv + att[hi] - dfn[ai])
        la = np.exp(mu + dl * lgv + att[ai] - dfn[hi])
        nll = np.sum(w * (lh - hg * np.log(lh))) + np.sum(w * (la - ag * np.log(la)))
        nll += l2 * (att @ att + dfn @ dfn)
        rh, ra = w * (lh - hg), w * (la - ag)
        g = np.zeros_like(theta)
        g[0] = rh.sum() + ra.sum()
        g[1] = rh.sum()
        if off:
            g[2] = ((rh + ra) * lgv).sum()
        ga = np.bincount(hi, rh, n_teams) + np.bincount(ai, ra, n_teams) + 2 * l2 * att
        gd = -np.bincount(ai, rh, n_teams) - np.bincount(hi, ra, n_teams) + 2 * l2 * dfn
        g[2 + off:2 + off + n_teams], g[2 + off + n_teams:] = ga, gd
        return nll, g

    x0 = np.zeros(2 + off + 2 * n_teams)
    x0[0] = np.log(max(np.average(np.r_[hg, ag], weights=np.r_[w, w]), 0.1))
    r = minimize(f, x0, jac=True, method="L-BFGS-B")
    return np.r_[r.x[:2], r.x[2 + off:]]


def poisson_1x2(lh: np.ndarray, la: np.ndarray, max_goals: int) -> np.ndarray:
    g = np.arange(max_goals + 1)
    ph = poisson.pmf(g[None, :], lh[:, None])
    pa = poisson.pmf(g[None, :], la[:, None])
    mat = ph[:, :, None] * pa[:, None, :]
    home = np.tril(np.ones((max_goals + 1,) * 2), -1)
    p = np.stack([(mat * home).sum((1, 2)), np.trace(mat, axis1=1, axis2=2), (mat * home.T).sum((1, 2))], 1)
    return p / p.sum(1, keepdims=True)


def predict_poisson(df: pd.DataFrame, first_season: int, p: PoissonParams, return_lambdas: bool = False,
                    d2: pd.DataFrame | None = None):
    out = np.full((len(df), 3), np.nan)
    lam = np.full((len(df), 2), np.nan)
    th, ta = blended_goals(df, p.shot_weight)
    pool = df[["home", "away", "date", "result"]].assign(tg_h=th, tg_a=ta, lg=0.0)
    if p.use_bl2 and d2 is not None and len(d2):
        h2, a2 = blended_goals(d2, p.shot_weight)
        pool = pd.concat([pool, d2[["home", "away", "date", "result"]].assign(tg_h=h2, tg_a=a2, lg=1.0)],
                         ignore_index=True)
    pdates = pool["date"].to_numpy()
    pplayed = pool["result"].notna().to_numpy()
    use_lg = bool(pool["lg"].any())
    dates = df["date"].to_numpy()
    season_teams = {s: set(g["home"]) | set(g["away"]) for s, g in df.groupby("season")}
    for s in sorted(df["season"].unique()):
        if s < first_season:
            continue
        prev = season_teams.get(s - 1, set())
        relegated = prev - season_teams[s]
        sm = (df["season"] == s).to_numpy()
        for d in np.unique(dates[sm]):
            target = np.where(sm & (dates == d))[0]
            age = (d - pdates).astype("timedelta64[D]").astype(float)
            tr = pplayed & (age > 0) & (age <= p.window_days)
            if (tr & (pool["lg"].to_numpy() == 0)).sum() < 150:
                continue
            tdf = pool[tr]
            names = sorted(set(tdf["home"]) | set(tdf["away"]) | season_teams[s])
            ix = {t: i for i, t in enumerate(names)}
            theta = fit_poisson(
                tdf["home"].map(ix).to_numpy(), tdf["away"].map(ix).to_numpy(),
                tdf["tg_h"].to_numpy(float), tdf["tg_a"].to_numpy(float),
                np.exp(-p.xi * age[tr]), len(names), p.l2,
                tdf["lg"].to_numpy() if use_lg else None,
            )
            mu, h = theta[0], theta[1]
            att, dfn = theta[2:2 + len(names)].copy(), theta[2 + len(names):].copy()
            # Aufsteiger ohne Daten im Fenster: Stärke der Absteiger der Vorsaison übernehmen
            seen = set(tdf["home"]) | set(tdf["away"])
            rel_idx = [ix[t] for t in relegated if t in ix]
            for t in season_teams[s] - seen:
                if rel_idx:
                    att[ix[t]], dfn[ix[t]] = att[rel_idx].mean(), dfn[rel_idx].mean()
            hi = df.loc[target, "home"].map(ix).to_numpy()
            ai = df.loc[target, "away"].map(ix).to_numpy()
            lh, la = np.exp(mu + h + att[hi] - dfn[ai]), np.exp(mu + att[ai] - dfn[hi])
            out[target] = poisson_1x2(lh, la, p.max_goals)
            lam[target] = np.c_[lh, la]
    return (out, lam) if return_lambdas else out


def dc_tau(lh, la, rho):
    """Dixon-Coles-Korrekturfaktoren für 0:0, 1:0, 0:1, 1:1 (je Spiel)."""
    return np.stack([1 - lh * la * rho, 1 + la * rho, 1 + lh * rho, 1 - rho * np.ones_like(lh)], 1)


def dixon_coles_1x2(lh: np.ndarray, la: np.ndarray, rho: float, max_goals: int = 10) -> np.ndarray:
    g = np.arange(max_goals + 1)
    mat = poisson.pmf(g[None, :], lh[:, None])[:, :, None] * poisson.pmf(g[None, :], la[:, None])[:, None, :]
    t = dc_tau(lh, la, rho)
    mat[:, 0, 0] *= t[:, 0]; mat[:, 1, 0] *= t[:, 1]; mat[:, 0, 1] *= t[:, 2]; mat[:, 1, 1] *= t[:, 3]
    mat /= mat.sum((1, 2), keepdims=True)
    home = np.tril(np.ones((max_goals + 1,) * 2), -1)
    return np.stack([(mat * home).sum((1, 2)), np.trace(mat, axis1=1, axis2=2), (mat * home.T).sum((1, 2))], 1)


def fit_rho(lh, la, hg, ag) -> float:
    """ρ per Maximum-Likelihood auf bereits gespielten Spielen mit vorab geschätzten λ."""
    hg, ag = hg.astype(int), ag.astype(int)

    def nll(rho):
        t = dc_tau(lh, la, rho)
        f = np.ones(len(lh))
        f[(hg == 0) & (ag == 0)] = t[(hg == 0) & (ag == 0), 0]
        f[(hg == 1) & (ag == 0)] = t[(hg == 1) & (ag == 0), 1]
        f[(hg == 0) & (ag == 1)] = t[(hg == 0) & (ag == 1), 2]
        f[(hg == 1) & (ag == 1)] = t[(hg == 1) & (ag == 1), 3]
        return -np.log(np.clip(f, 1e-9, None)).sum()

    from scipy.optimize import minimize_scalar
    return float(minimize_scalar(nll, bounds=(-0.3, 0.3), method="bounded").x)


def predict_dixon_coles(df: pd.DataFrame, lam: np.ndarray, first_season: int, max_goals: int = 10):
    """ρ je Saison nur aus Vorsaisons (walk-forward), λ aus dem Poisson-Modell."""
    out = np.full((len(df), 3), np.nan)
    rhos = {}
    ok = ~np.isnan(lam).any(1) & df["result"].notna().to_numpy()
    for s in sorted(df["season"].unique()):
        if s < first_season:
            continue
        tr = ok & (df["season"] < s).to_numpy()
        rho = fit_rho(lam[tr, 0], lam[tr, 1], df["hg"].to_numpy()[tr], df["ag"].to_numpy()[tr]) if tr.sum() >= 300 else 0.0
        m = (df["season"] == s).to_numpy() & ~np.isnan(lam).any(1)
        out[m] = dixon_coles_1x2(lam[m, 0], lam[m, 1], rho, max_goals)
        rhos[int(s)] = rho
    return out, rhos


def score_matrix(lh: float, la: float, max_goals: int = 10, rho: float = 0.0) -> np.ndarray:
    """Ergebnis-Matrix; rho ≠ 0 = Dixon-Coles-Korrektur der niedrigen Ergebnisse."""
    g = np.arange(max_goals + 1)
    m = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    if rho:
        t = dc_tau(np.array([lh]), np.array([la]), rho)[0]
        m[0, 0] *= t[0]; m[1, 0] *= t[1]; m[0, 1] *= t[2]; m[1, 1] *= t[3]
    return m / m.sum()


def score_summary(lh: float, la: float, top: int = 5, max_goals: int = 10, rho: float = 0.0) -> dict:
    """Wahrscheinlichste Ergebnisse und P(über 2,5 Tore) aus der (Dixon-Coles-)Ergebnis-Matrix."""
    m = score_matrix(lh, la, max_goals, rho)
    flat = np.argsort(m, axis=None)[::-1][:top]
    scores = [[int(i // m.shape[1]), int(i % m.shape[1]), float(m.flat[i])] for i in flat]
    i, j = np.indices(m.shape)
    return {"lambda_home": float(lh), "lambda_away": float(la), "top_scores": scores,
            "p_over25": float(m[(i + j) > 2].sum())}
