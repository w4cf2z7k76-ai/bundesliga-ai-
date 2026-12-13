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


# -------------------------------------------------------------------- Elo
@dataclass
class EloParams:
    k: float = 20.0
    home_adv: float = 60.0      # Elo-Punkte
    regress: float = 0.25       # Rückführung zum Mittel zwischen Saisons
    init: float = 1500.0

    @property
    def version(self) -> str:
        return f"elo-v1(k={self.k:g},h={self.home_adv:g},r={self.regress:g})"


def elo_ratings_walkforward(df: pd.DataFrame, p: EloParams) -> np.ndarray:
    """Elo-Differenz (Heim + Heimvorteil − Gast) / 400 vor jedem Spiel."""
    ratings: dict[str, float] = {}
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
        else:
            for t in teams_now:
                ratings[t] = p.init
        prev_teams = teams_now
        for _, ddf in sdf.groupby("date", sort=True):
            idx = ddf.index.to_numpy()
            rh = np.array([ratings[t] for t in ddf["home"]])
            ra = np.array([ratings[t] for t in ddf["away"]])
            diff[idx] = (rh + p.home_adv - ra) / 400.0
            for i, h, a, hg, ag in zip(idx, ddf["home"], ddf["away"], ddf["hg"], ddf["ag"]):
                if pd.isna(hg):
                    continue
                e = 1 / (1 + 10 ** (-diff[i]))
                sc = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
                ratings[h] += p.k * (sc - e)
                ratings[a] -= p.k * (sc - e)
    return diff


def predict_elo(df: pd.DataFrame, first_season: int, p: EloParams, burn_in_seasons: int = 1) -> np.ndarray:
    """Elo-Differenz -> 1X2 über geordnetes Logit, je Saison auf allen Vorsaisons gefittet."""
    diff = elo_ratings_walkforward(df, p)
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
    return out


# ---------------------------------------------------------------- Poisson
@dataclass
class PoissonParams:
    xi: float = 0.002          # Zerfall pro Tag (Halbwertszeit = ln2/xi)
    window_days: int = 730
    l2: float = 2.0            # Shrinkage der Team-Parameter Richtung Liga-Mittel
    max_goals: int = 10

    @property
    def version(self) -> str:
        return f"poisson-v1(xi={self.xi:g},win={self.window_days},l2={self.l2:g})"


def fit_poisson(hi, ai, hg, ag, w, n_teams, l2):
    """Gewichtete MLE: log λ_H = μ + h + att_H − def_A ; log λ_A = μ + att_A − def_H."""

    def f(theta):
        mu, h = theta[0], theta[1]
        att, dfn = theta[2:2 + n_teams], theta[2 + n_teams:]
        lh = np.exp(mu + h + att[hi] - dfn[ai])
        la = np.exp(mu + att[ai] - dfn[hi])
        nll = np.sum(w * (lh - hg * np.log(lh))) + np.sum(w * (la - ag * np.log(la)))
        nll += l2 * (att @ att + dfn @ dfn)
        rh, ra = w * (lh - hg), w * (la - ag)
        g = np.zeros_like(theta)
        g[0] = rh.sum() + ra.sum()
        g[1] = rh.sum()
        ga = np.bincount(hi, rh, n_teams) + np.bincount(ai, ra, n_teams) + 2 * l2 * att
        gd = -np.bincount(ai, rh, n_teams) - np.bincount(hi, ra, n_teams) + 2 * l2 * dfn
        g[2:2 + n_teams], g[2 + n_teams:] = ga, gd
        return nll, g

    x0 = np.zeros(2 + 2 * n_teams)
    x0[0] = np.log(max(np.average(np.r_[hg, ag], weights=np.r_[w, w]), 0.1))
    r = minimize(f, x0, jac=True, method="L-BFGS-B")
    return r.x


def poisson_1x2(lh: np.ndarray, la: np.ndarray, max_goals: int) -> np.ndarray:
    g = np.arange(max_goals + 1)
    ph = poisson.pmf(g[None, :], lh[:, None])
    pa = poisson.pmf(g[None, :], la[:, None])
    mat = ph[:, :, None] * pa[:, None, :]
    home = np.tril(np.ones((max_goals + 1,) * 2), -1)
    p = np.stack([(mat * home).sum((1, 2)), np.trace(mat, axis1=1, axis2=2), (mat * home.T).sum((1, 2))], 1)
    return p / p.sum(1, keepdims=True)


def predict_poisson(df: pd.DataFrame, first_season: int, p: PoissonParams, return_lambdas: bool = False):
    out = np.full((len(df), 3), np.nan)
    lam = np.full((len(df), 2), np.nan)
    dates = df["date"].to_numpy()
    played = df["result"].notna().to_numpy()
    season_teams = {s: set(g["home"]) | set(g["away"]) for s, g in df.groupby("season")}
    for s in sorted(df["season"].unique()):
        if s < first_season:
            continue
        prev = season_teams.get(s - 1, set())
        relegated = prev - season_teams[s]
        sm = (df["season"] == s).to_numpy()
        for d in np.unique(dates[sm]):
            target = np.where(sm & (dates == d))[0]
            age = (d - dates).astype("timedelta64[D]").astype(float)
            tr = played & (age > 0) & (age <= p.window_days)
            if tr.sum() < 150:
                continue
            tdf = df[tr]
            names = sorted(set(tdf["home"]) | set(tdf["away"]) | season_teams[s])
            ix = {t: i for i, t in enumerate(names)}
            theta = fit_poisson(
                tdf["home"].map(ix).to_numpy(), tdf["away"].map(ix).to_numpy(),
                tdf["hg"].to_numpy(float), tdf["ag"].to_numpy(float),
                np.exp(-p.xi * age[tr]), len(names), p.l2,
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


def score_matrix(lh: float, la: float, max_goals: int = 10) -> np.ndarray:
    g = np.arange(max_goals + 1)
    m = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    return m / m.sum()


def score_summary(lh: float, la: float, top: int = 5, max_goals: int = 10) -> dict:
    """Wahrscheinlichste Ergebnisse und P(über 2,5 Tore) aus zwei unabhängigen Poisson-Verteilungen."""
    m = score_matrix(lh, la, max_goals)
    flat = np.argsort(m, axis=None)[::-1][:top]
    scores = [[int(i // m.shape[1]), int(i % m.shape[1]), float(m.flat[i])] for i in flat]
    i, j = np.indices(m.shape)
    return {"lambda_home": float(lh), "lambda_away": float(la), "top_scores": scores,
            "p_over25": float(m[(i + j) > 2].sum())}
