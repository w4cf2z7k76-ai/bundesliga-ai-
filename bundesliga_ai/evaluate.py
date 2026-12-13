"""Kennzahlen, zeitliche Splits und Unsicherheitsintervalle."""
from __future__ import annotations

import numpy as np
import pandas as pd

# Zeitfenster (Startjahr der Saison). Angepasst an die verfügbare Historie ab 2016/17,
# siehe README. Vor dem ersten Training festgeschrieben – nicht nachträglich ändern.
SPLITS = {
    "train": (2016, 2018),        # 2016/17–2018/19: Aufwärmen der Ratings, erste Fits
    "validation": (2019, 2022),   # 2019/20–2022/23: Parameterwahl
    "test": (2023, 2025),         # 2023/24–2025/26: gesperrter Abschlusstest
}


def split_mask(df: pd.DataFrame, split: str) -> np.ndarray:
    a, b = SPLITS[split]
    return ((df["season"] >= a) & (df["season"] <= b) & df["result"].notna()).to_numpy()


def per_match_scores(p: np.ndarray, y: np.ndarray) -> dict[str, np.ndarray]:
    onehot = np.eye(3)[y]
    p = np.clip(p, 1e-12, 1)
    cum_p, cum_o = np.cumsum(p, 1)[:, :2], np.cumsum(onehot, 1)[:, :2]
    return {
        "log_loss": -np.log(p[np.arange(len(y)), y]),
        "brier": ((p - onehot) ** 2).sum(1),
        "rps": ((cum_p - cum_o) ** 2).sum(1) / 2,
        "accuracy": (p.argmax(1) == y).astype(float),
    }


def metrics(p: np.ndarray, y: np.ndarray) -> dict[str, float]:
    s = per_match_scores(p, y)
    return {k: float(v.mean()) for k, v in s.items()} | {"n": int(len(y))}


def grouped_bootstrap_diff(loss_a: np.ndarray, loss_b: np.ndarray, groups: np.ndarray,
                           n_boot: int = 2000, seed: int = 7) -> tuple[float, float, float]:
    """Mittlere Differenz a−b mit 95-%-Intervall; Resampling ganzer Spielwochen."""
    rng = np.random.default_rng(seed)
    ug, inv = np.unique(groups, return_inverse=True)
    d = loss_a - loss_b
    sums, counts = np.bincount(inv, d), np.bincount(inv)
    boots = np.empty(n_boot)
    for i in range(n_boot):
        pick = rng.integers(0, len(ug), len(ug))
        boots[i] = sums[pick].sum() / counts[pick].sum()
    return float(d.mean()), float(np.quantile(boots, 0.025)), float(np.quantile(boots, 0.975))


def calibration_table(p: np.ndarray, y: np.ndarray, bins=(0, .2, .3, .4, .5, .6, .7, 1.0001)) -> pd.DataFrame:
    """Alle drei Ausgänge gepoolt: vorhergesagte vs. beobachtete Häufigkeit je Bin."""
    flat_p = p.ravel()
    flat_o = np.eye(3)[y].ravel()
    cat = pd.cut(flat_p, bins, right=False)
    t = pd.DataFrame({"bin": cat, "p": flat_p, "o": flat_o}).groupby("bin", observed=True).agg(
        n=("p", "size"), vorhergesagt=("p", "mean"), beobachtet=("o", "mean"))
    return t.reset_index()
