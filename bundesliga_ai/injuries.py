"""Phase 4: Verletzungen und Sperren (API-Football) als Zusatzinformation.

Frage: Wird das App-Modell `elo+dc-mean-v2` besser, wenn es weiß, wie viele Spieler je Team
vor dem Spiel als fehlend („Missing Fixture“: Verletzung, Sperre, Krankheit) oder fraglich
(„Questionable“) gemeldet sind?

Datenquelle: API-Football v3 (https://v3.football.api-sports.io), Liga-ID 78 (Bundesliga).
- Schlüssel NUR aus der Umgebungsvariable API_FOOTBALL_KEY (nie im Code, Log oder Bericht).
- Jede Antwort wird unverändert unter data/raw/api-football/ archiviert, mit URL (ohne Schlüssel),
  Abrufzeit (UTC) und SHA-256. Vorhandene Dateien werden wiederverwendet (Abfragebudget).
- Gratis-Plan: 100 Abfragen/Tag, nur ein Teil der Saisons. Welche, wird zuerst über /leagues
  und die Fehlermeldungen der API ermittelt und im Bericht ausgewiesen.

Leakage-Vorbehalt: Die API ordnet Ausfälle einem Spiel zu. Ob jede Meldung schon vor Anpfiff
vorlag, ist nicht belegt (spätere Nachträge sind möglich). Ein Gewinn wäre deshalb eine Obergrenze.

Regel: übernommen wird die Erweiterung nur, wenn sie auf der Validierung (2019/20–2022/23) um
mindestens 0,0005 Log Loss UND im Test (2023/24–2025/26) besser ist als das App-Modell. Zusätzlich
wird der Abstand zum Markt (Ø vorab) berichtet und geprüft, ob Markt + Ausfälle den Markt schlägt.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import logsumexp

from . import db, models, teams
from . import evaluate as ev
from .cli import DB_PATH, LAST_COMPLETE, RAW_DIR, REPORTS, load_frame
from .market_blend import app_model

BASE_URL = "https://v3.football.api-sports.io"
LEAGUE = 78
RAW = RAW_DIR / "api-football"
MIN_GAIN = 0.0005
MIN_INTERVAL = float(os.environ.get("API_FOOTBALL_MIN_INTERVAL", "6.5"))   # Sekunden zwischen Abfragen
FIRST_SEASON = 2016

# Schreibweisen von API-Football, die teams.py (noch) nicht kennt
EXTRA_ALIASES = {
    "SpVgg Greuther Furth": "fuerth", "Greuther Fürth": "fuerth", "1. FC Nurnberg": "nuernberg",
    "Darmstadt 98": "darmstadt", "1.FC Köln": "koeln", "FC Cologne": "koeln", "Hamburger SV": "hamburg",
    "Borussia Monchengladbach": "gladbach", "Bayern Munchen": "bayern", "FC Heidenheim": "heidenheim",
    "SV Elversberg": "elversberg", "Fortuna Dusseldorf": "duesseldorf", "1. FC Koln": "koeln",
}


def team_id(name: str) -> str | None:
    if name in EXTRA_ALIASES:
        return EXTRA_ALIASES[name]
    try:
        return teams.team_id(name)
    except teams.UnknownTeam:
        return None


# ============================================================== Abruf + Archiv
class Budget:
    def __init__(self, max_calls: int):
        self.left = max_calls
        self.used = 0
        self.last_error = None


def _key_name(endpoint: str, params: dict) -> str:
    tag = "_".join(f"{k}-{v}" for k, v in sorted(params.items()))
    return f"{endpoint.strip('/').replace('/', '-')}_{tag}" if tag else endpoint.strip("/")


def cached(endpoint: str, params: dict) -> dict | None:
    files = sorted(RAW.glob(f"{_key_name(endpoint, params)}__*.json"))
    files = [f for f in files if not f.name.endswith(".meta.json")]
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def get(endpoint: str, params: dict, budget: Budget, refresh: bool = False) -> dict | None:
    """Antwort aus dem Archiv oder (falls Schlüssel + Budget vorhanden) frisch von der API."""
    if not refresh:
        c = cached(endpoint, params)
        if c is not None:
            return c
    key = os.environ.get("API_FOOTBALL_KEY", "").strip()
    if not key or budget.left <= 0:
        return None
    url = f"{BASE_URL}/{endpoint.strip('/')}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    req = urllib.request.Request(url, headers={"x-apisports-key": key, "User-Agent": "bundesliga-ai-research/0.1"})
    for attempt in range(3):
        time.sleep(MIN_INTERVAL)                 # Gratis-Plan: höchstens 10 Abfragen pro Minute
        budget.left -= 1
        budget.used += 1
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            print(f"  {endpoint} {params}: HTTP {e.code}")
            return None
        parsed = json.loads(data)
        errs = parsed.get("errors")
        if isinstance(errs, dict) and "rateLimit" in errs and attempt < 2 and budget.left > 0:
            print(f"  {endpoint} {params}: Minutenlimit, warte 65 s")
            time.sleep(65)
            continue
        break
    if isinstance(errs, dict) and any(k in errs for k in ("requests", "rateLimit", "token", "access")):
        # Tageslimit/Zugangsfehler: nicht archivieren, sonst blockiert die Fehlermeldung spätere Läufe
        print(f"  {endpoint} {params}: {errs} – nicht archiviert")
        budget.last_error = str(errs)[:200]
        budget.left = 0
        return parsed
    RAW.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    sha = hashlib.sha256(data).hexdigest()
    path = RAW / f"{_key_name(endpoint, params)}__{now:%Y%m%dT%H%M%SZ}__{sha[:12]}.json"
    path.write_bytes(data)
    path.with_suffix(".json.meta.json").write_text(json.dumps(
        {"url": url, "official_url": url, "fetched_at": now.isoformat(), "sha256": sha,
         "note": "API-Football v3; Schlüssel per Header, nicht archiviert"}, indent=2), encoding="utf-8")
    return parsed


def get_all_pages(endpoint: str, params: dict, budget: Budget) -> tuple[list, dict]:
    """Alle Seiten einer Antwort; gibt (Einträge, Fehler) zurück."""
    first = get(endpoint, params, budget)
    if first is None:
        return [], {"budget": "nicht abgerufen (kein Schlüssel oder Budget erschöpft)"}
    errors = first.get("errors") or {}
    items = list(first.get("response") or [])
    total = (first.get("paging") or {}).get("total", 1) or 1
    for page in range(2, total + 1):
        nxt = get(endpoint, {**params, "page": page}, budget)
        if nxt is None:
            errors = {**(errors if isinstance(errors, dict) else {}), "page": f"Seite {page} fehlt"}
            break
        e = nxt.get("errors")
        if e:
            errors = {**(errors if isinstance(errors, dict) else {}), f"Seite {page}": str(e)[:200]}
            break
        items += nxt.get("response") or []
    return items, errors if isinstance(errors, dict) else {"errors": str(errors)}


def fetch_all(seasons: list[int], max_calls: int) -> dict:
    """Prüft Plan und Abdeckung, lädt dann Spielplan + Ausfälle je Saison (neueste zuerst)."""
    budget = Budget(max_calls)
    info: dict = {"seasons": {}}
    st = get("status", {}, budget, refresh=True)
    if st and isinstance(st.get("response"), dict):
        r = st["response"]
        info["plan"] = (r.get("subscription") or {}).get("plan")
        info["requests_today"] = r.get("requests")
    lg = get("leagues", {"id": LEAGUE}, budget)
    cov = {}
    if lg and lg.get("response"):
        for s in lg["response"][0].get("seasons", []):
            c = s.get("coverage") or {}
            cov[int(s["year"])] = {"injuries": c.get("injuries"),
                                   "lineups": (c.get("fixtures") or {}).get("lineups")}
    info["coverage"] = cov
    for s in sorted(seasons, reverse=True):
        if cov and cov.get(s, {}).get("injuries") is False:
            info["seasons"][s] = {"status": "keine Verletzungsdaten laut /leagues"}
            continue
        inj, e1 = get_all_pages("injuries", {"league": LEAGUE, "season": s}, budget)
        if e1 or not inj:
            info["seasons"][s] = {"status": "nicht verfügbar", "errors": e1, "n_injuries": len(inj)}
            continue
        fx, e2 = get_all_pages("fixtures", {"league": LEAGUE, "season": s}, budget)
        info["seasons"][s] = {"status": "ok" if fx and not e2 else "Spielplan fehlt", "errors": e2,
                              "n_injuries": len(inj), "n_fixtures": len(fx)}
    # Spielerbedeutung: Einsatzminuten der Vorsaison (für die erste Saison mit Daten: dieselbe Saison)
    ok_seasons = sorted(s for s, r in info["seasons"].items() if r.get("status") == "ok")
    info["players"] = {}
    # Gratis-Plan erlaubt höchstens Seite 3 -> ligaweit nur 60 Spieler. Daher je Verein abrufen (2–3 Seiten).
    for s in sorted({weight_season(s, ok_seasons) for s in ok_seasons}):
        team_ids = season_team_ids(s)
        n, errs = 0, {}
        for tid in team_ids:
            pl, e = get_all_pages("players", {"season": s, "team": tid}, budget)
            n += len(pl)
            if e:
                errs[tid] = e
        info["players"][s] = {"n_players": n, "n_teams": len(team_ids), "errors": errs, "complete": not errs}
    info["calls_used"] = budget.used
    info["stop_reason"] = budget.last_error
    return info


def weight_season(s: int, ok_seasons: list[int]) -> int:
    """Vorsaison, wenn sie Daten hat; sonst (erste Saison, nur Training) die Saison selbst."""
    return s - 1 if (s - 1) in ok_seasons else s


def season_team_ids(season: int) -> list[int]:
    fx = cached("fixtures", {"league": LEAGUE, "season": season}) or {}
    return sorted({f["teams"][side]["id"] for f in fx.get("response") or [] for side in ("home", "away")})


def _pages(params: dict) -> list[dict] | None:
    first = cached("players", params)
    if not first or first.get("errors") or not first.get("response"):
        return None
    pages = [first]
    for p in range(2, ((first.get("paging") or {}).get("total", 1) or 1) + 1):
        nxt = cached("players", {**params, "page": p})
        if not nxt or nxt.get("errors"):
            break      # Gratis-Plan: Seite > 3 gesperrt (nur bei sehr großen Kadern); fehlende Spieler -> NEW_PLAYER_WEIGHT
        pages.append(nxt)
    return pages


def player_minutes(season: int) -> dict[int, float] | None:
    """Spieler-ID -> Anteil an möglichen Bundesliga-Minuten (34 × 90) einer Saison, nur aus dem Archiv.
    Nur wenn für ALLE Vereine Kaderdaten vorliegen, sonst None. Bei Kadern über 60 Einträgen (Gratis-Plan: max. 3 Seiten)
    fehlen einzelne Spieler; sie bekommen das Standardgewicht wie Neuzugänge (im Bericht ausgewiesen)."""
    teams_ = season_team_ids(season)
    if not teams_:
        return None
    out: dict[int, float] = {}
    for tid in teams_:
        pages = _pages({"season": season, "team": tid})
        if pages is None:
            return None
        for pg in pages:
            for it in pg.get("response") or []:
                mins = sum(((st.get("games") or {}).get("minutes") or 0) for st in it.get("statistics") or []
                           if (st.get("league") or {}).get("id") == LEAGUE)
                out[it["player"]["id"]] = max(out.get(it["player"]["id"], 0.0), mins / 3060.0)
    return {k: min(v, 1.0) for k, v in out.items()}


# ============================================================== Merkmale
NEW_PLAYER_WEIGHT = 0.25   # Spieler ohne Bundesliga-Minuten in der Gewichtssaison (z. B. Neuzugang)
REGULAR = 0.5              # Stammspieler: mindestens die Hälfte der möglichen Minuten


def load_absences(seasons: list[int]) -> tuple[pd.DataFrame, list[str]]:
    """Je Spiel (season, home, away): Anzahl fehlender/fraglicher Spieler je Team (nur Archiv),
    dazu fehlende Spieler gewichtet nach Einsatzminuten der Vorsaison (w_h/w_a) und fehlende Stammspieler (reg_h/reg_a)."""
    rows, unknown = [], set()
    ok_seasons = [s for s in seasons if (cached("injuries", {"league": LEAGUE, "season": s}) or {}).get("response")
                  and not (cached("injuries", {"league": LEAGUE, "season": s}) or {}).get("errors")]
    for s in seasons:
        mins = player_minutes(weight_season(s, ok_seasons)) if s in ok_seasons else None
        inj = cached("injuries", {"league": LEAGUE, "season": s})
        fx = cached("fixtures", {"league": LEAGUE, "season": s})
        if not inj or not fx or inj.get("errors") or not inj.get("response"):
            continue
        inj_items = list(inj["response"])
        total = (inj.get("paging") or {}).get("total", 1) or 1
        for p in range(2, total + 1):
            inj_items += (cached("injuries", {"league": LEAGUE, "season": s, "page": p}) or {}).get("response") or []
        fixtures = {}
        for f in fx.get("response") or []:
            h, a = f["teams"]["home"], f["teams"]["away"]
            hid, aid = team_id(h["name"]), team_id(a["name"])
            for t, tid in [(h, hid), (a, aid)]:
                if tid is None:
                    unknown.add(t["name"])
            if hid and aid:
                fixtures[f["fixture"]["id"]] = {"season": s, "home": hid, "away": aid,
                                                "home_api": h["id"], "away_api": a["id"],
                                                "miss_h": 0, "miss_a": 0, "q_h": 0, "q_a": 0,
                                                "w_h": 0.0 if mins else np.nan, "w_a": 0.0 if mins else np.nan,
                                                "reg_h": 0 if mins else np.nan, "reg_a": 0 if mins else np.nan,
                                                "_seen": set()}
        for it in inj_items:
            fid = (it.get("fixture") or {}).get("id")
            if fid not in fixtures:
                continue
            f = fixtures[fid]
            side = "h" if it["team"]["id"] == f["home_api"] else "a" if it["team"]["id"] == f["away_api"] else None
            if side is None:
                continue
            pl = it.get("player") or {}
            if (pl.get("id"), side) in f["_seen"]:          # doppelte Meldung desselben Spielers
                continue
            f["_seen"].add((pl.get("id"), side))
            typ = pl.get("type", "")
            f[("miss_" if typ == "Missing Fixture" else "q_") + side] += 1
            if mins and typ == "Missing Fixture":
                w = mins.get(pl.get("id"), NEW_PLAYER_WEIGHT)
                f["w_" + side] += w
                f["reg_" + side] += int(w >= REGULAR)
        rows += list(fixtures.values())
    out = pd.DataFrame(rows, columns=["season", "home", "away", "miss_h", "miss_a", "q_h", "q_a",
                                      "w_h", "w_a", "reg_h", "reg_a"])
    return out, sorted(unknown)


# ============================================================== Modell
def fit_adjust(lp: np.ndarray, X: np.ndarray, y: np.ndarray, l2: float) -> np.ndarray:
    """logit = log p_basis + [X·b, 0, −X·b] + [cH, 0, cA]; L2 zieht alles gegen 0 (= Basis)."""
    k = X.shape[1]

    def nll(t):
        b, cH, cA = t[:k], t[k], t[k + 1]
        s = X @ b
        z = lp + np.column_stack([s + cH, np.zeros(len(s)), -s + cA])
        z = z - logsumexp(z, axis=1, keepdims=True)
        return -z[np.arange(len(y)), y].sum() + l2 * (t ** 2).sum()

    return minimize(nll, np.zeros(k + 2), method="L-BFGS-B").x


def adjust_probs(lp: np.ndarray, X: np.ndarray, t: np.ndarray) -> np.ndarray:
    k = X.shape[1]
    s = X @ t[:k]
    z = lp + np.column_stack([s + t[k], np.zeros(len(s)), -s + t[k + 1]])
    return np.exp(z - logsumexp(z, axis=1, keepdims=True))


def predict_walk_forward(df, base, X, y, l2, min_train=150):
    """Gewichte je Saison nur aus Vorsaisons mit Ausfalldaten."""
    lp = np.log(np.clip(base, 1e-9, 1))
    ok = ~np.isnan(base).any(1) & ~np.isnan(X).any(1)
    played = df["result"].notna().to_numpy()
    out, params = np.full(base.shape, np.nan), {}
    for s in sorted(df.loc[ok, "season"].unique()):
        tr = ok & played & (df["season"] < s).to_numpy()
        sm = ok & (df["season"] == s).to_numpy()
        if tr.sum() < min_train:
            continue
        t = fit_adjust(lp[tr], X[tr], y[tr], l2)
        out[sm] = adjust_probs(lp[sm], X[sm], t)
        params[int(s)] = [round(float(v), 4) for v in t]
    return out, params


FEATURES = {
    "Kontrolle: ohne Ausfälle (nur Kalibrierung)": lambda d: np.zeros((len(d), 1)),
    "Fehlende (Diff.)": lambda d: (d["miss_h"] - d["miss_a"]).to_numpy(float)[:, None],
    "Fehlende + Fragliche (Diff.)": lambda d: np.column_stack([d["miss_h"] - d["miss_a"], d["q_h"] - d["q_a"]]).astype(float),
    "Fehlende gewichtet nach Minuten (Diff.)": lambda d: (d["w_h"] - d["w_a"]).to_numpy(float)[:, None],
    "Fehlende Stammspieler (Diff.)": lambda d: (d["reg_h"] - d["reg_a"]).to_numpy(float)[:, None],
}


def run(max_calls: int = 90) -> dict:
    con = db.connect(DB_PATH)
    df = load_frame(con)
    df = df[df["season"] <= LAST_COMPLETE].reset_index(drop=True)
    seasons = list(range(FIRST_SEASON, LAST_COMPLETE + 1))
    fetch = fetch_all(seasons, max_calls)
    ab, unknown = load_absences(seasons)
    df = df.merge(ab, on=["season", "home", "away"], how="left")
    y = np.nan_to_num(models.outcome_index(df["result"]).astype(float), nan=0).astype(int)
    val, test = ev.split_mask(df, "validation"), ev.split_mask(df, "test")
    has = df["miss_h"].notna().to_numpy()
    chosen = json.loads((REPORTS / "evaluation_summary.json").read_text(encoding="utf-8"))["chosen"]

    P = {"App-Modell (elo+dc-mean-v2)": app_model(df, chosen),
         "Markt Ø vorab": models.market_probs(df[["avg_H", "avg_D", "avg_A"]].to_numpy())}
    app, mkt = "App-Modell (elo+dc-mean-v2)", "Markt Ø vorab"
    grids, notes = {}, {}
    covered = sorted(int(s) for s in df.loc[has, "season"].unique())
    if len(covered) < 2:
        out = {"fetch": fetch, "covered": covered, "unknown_teams": unknown, "results": {},
               "verdict": "kein Test möglich: weniger als zwei Saisons mit Ausfalldaten"}
        _write(out)
        return out

    for base_name, tag in [(app, "App"), (mkt, "Markt")]:
        for ctrl in (True, False):
          g = []
          for fn, f in FEATURES.items():
            if fn.startswith("Kontrolle") != ctrl:
                continue
            X = np.full((len(df), f(df.iloc[:1]).shape[1]), np.nan)
            X[has] = f(df[has])
            for l2 in [1.0, 10.0, 100.0]:
                pr, prm = predict_walk_forward(df, P[base_name], X, y, l2)
                m = val & ~np.isnan(pr).any(1)
                v = ev.metrics(pr[m], y[m])["log_loss"] if m.any() else np.nan
                g.append((v, fn, l2, pr, prm))
          g_ok = [t for t in g if not np.isnan(t[0])]
          best = min(g_ok, key=lambda t: t[0]) if g_ok else g[0]
          name = f"{tag} + nur Kalibrierung (Kontrolle)" if ctrl else f"{tag} + Ausfälle"
          P[name] = best[3]
          grids[name] = [(None if np.isnan(a) else round(a, 4), b, c) for a, b, c, *_ in g]
          notes[name] = f"Merkmale: {best[1]}, L2={best[2]:g}; Gewichte je Saison [b…, cH, cA]: {best[4]}"
          if not g_ok and not ctrl:
              # Ohne Validierung lässt sich keine Variante wählen: jede einzeln zeigen (nur als Hinweis)
              for v, fn, l2, pr, prm in g:
                  if l2 == 10.0:
                      hn = f"{tag} + {fn} [Hinweis]"
                      P[hn] = pr
                      notes[hn] = f"L2=10 fest; Gewichte je Saison [b…, cH, cA]: {prm}"

    common = np.ones(len(df), bool)
    for p in P.values():
        common &= ~np.isnan(p).any(1)
    week = pd.to_datetime(df["date"]).dt.strftime("%G-%V").to_numpy()
    res = {}
    for n, p in P.items():
        row = {}
        for split, mask in [("validation", val & common), ("test", test & common)]:
            if not mask.any():
                row[split] = None
                continue
            row[split] = ev.metrics(p[mask], y[mask])
            row[split]["n"] = int(mask.sum())
            row[split]["seasons"] = sorted(int(s) for s in df.loc[mask, "season"].unique())
            la = ev.per_match_scores(p[mask], y[mask])["log_loss"]
            for rn, key in [(app, "vs_app"), (mkt, "vs_market"), ("App + nur Kalibrierung (Kontrolle)", "vs_app_ctrl"),
                            ("Markt + nur Kalibrierung (Kontrolle)", "vs_mkt_ctrl")]:
                lb = ev.per_match_scores(P[rn][mask], y[mask])["log_loss"]
                row[split][key] = [float(v) for v in ev.grouped_bootstrap_diff(la, lb, week[mask])]
        res[n] = row

    def better(name, ref_key):
        r = res[name]
        if not r["validation"] or not r["test"]:
            return False
        return r["validation"][ref_key][0] <= -MIN_GAIN and r["test"][ref_key][0] < 0

    out = {"fetch": fetch, "covered": covered, "unknown_teams": unknown, "results": res,
           "notes": notes, "grids": grids,
           "verdict": {"App + Ausfälle schlägt App (Übernahmeregel)": better("App + Ausfälle", "vs_app"),
                       "App + Ausfälle schlägt auch die Kontrolle ohne Ausfälle": better("App + Ausfälle", "vs_app_ctrl"),
                       "Markt + Ausfälle schlägt Markt": better("Markt + Ausfälle", "vs_market"),
                       "Markt + Ausfälle schlägt auch die Kontrolle ohne Ausfälle": better("Markt + Ausfälle", "vs_mkt_ctrl")}}
    _write(out)
    return out


# ============================================================== Bericht
def _write(o: dict) -> None:
    (REPORTS / "injuries_summary.json").write_text(json.dumps(o, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    (REPORTS / "injuries_report.md").write_text(report(o), encoding="utf-8")


def _lbl(s: int) -> str:
    return f"{s}/{(s + 1) % 100:02d}"


def report(o: dict) -> str:
    f = o["fetch"]
    L = ["# Phase 4: Verletzungen und Sperren (API-Football)\n",
         f"Erstellt: {dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()} (UTC). "
         f"Quelle: API-Football v3, Liga 78, Rohdaten mit Abrufzeit und SHA-256 unter data/raw/api-football/ "
         f"(nicht im öffentlichen Repo). Plan: {f.get('plan')}, Abfragen in diesem Lauf: {f.get('calls_used')}"
         + (f", Abbruch: {f['stop_reason']}" if f.get("stop_reason") else "") + ".\n",
         "## Verfügbarkeit je Saison\n", "| Saison | laut /leagues | Abruf | Ausfälle | Spiele |", "|---|---|---|---|---|"]
    cov = {int(k): v for k, v in (f.get("coverage") or {}).items()}
    for s, r in sorted(((int(k), v) for k, v in f["seasons"].items())):
        err = "; ".join(f"{k}: {v}" for k, v in (r.get("errors") or {}).items())
        L.append(f"| {_lbl(s)} | {cov.get(s, {}).get('injuries')} | {r['status']}{' – ' + err if err else ''} | "
                 f"{r.get('n_injuries', '–')} | {r.get('n_fixtures', '–')} |")
    for ps, r in (f.get("players") or {}).items():
        L.append(f"Spielerminuten {_lbl(int(ps))}: {r['n_players']} Spieler aus {r.get('n_teams')} Vereinen"
                 + (f"; bei {len(r['errors'])} Verein(en) nur die ersten 60 Kadereinträge (Gratis-Plan max. 3 Seiten), "
                    f"fehlende Spieler mit Standardgewicht {NEW_PLAYER_WEIGHT}" if r.get("errors") else "")
                 + ".")
    L.append(f"\nSaisons mit verwertbaren Ausfalldaten: {', '.join(_lbl(s) for s in o['covered']) or 'keine'}.")
    if o.get("unknown_teams"):
        L.append(f"Nicht zugeordnete Vereinsnamen (Spiele fehlen): {', '.join(o['unknown_teams'])}.")
    if not o["results"]:
        L.append(f"\n**Ergebnis: {o['verdict']}.**")
        return "\n".join(L) + "\n"
    L += ["\n## Ergebnis (gemeinsame Spiele mit Ausfalldaten)\n",
          "Log Loss, kleiner ist besser. Δ mit 95-%-Intervall (Bootstrap über Spielwochen), negativ = besser.\n",
          "| Modell | Val Log Loss | Test Log Loss | Δ Test vs. App | Δ Test vs. Markt | Δ Test vs. eigene Kontrolle |",
          "|---|---|---|---|---|---|"]
    note_ctrl = ("Die Kontrollmodelle lernen dieselbe Nachkalibrierung (Heim-/Auswärts-Verschiebung), aber ohne Ausfälle. "
                 "Nur was „+ Ausfälle“ darüber hinaus gewinnt, stammt aus den Verletzungsdaten.\n")
    d = lambda x: f"{x[0]:+.4f} [{x[1]:+.4f}, {x[2]:+.4f}]"
    for n, r in o["results"].items():
        v, t = r["validation"], r["test"]
        L.append(f"| {n} | {v['log_loss']:.4f} | " if v else f"| {n} | – | ")
        ck = "vs_app_ctrl" if n.startswith("App +") else "vs_mkt_ctrl" if n.startswith("Markt +") else None
        L[-1] += (f"{t['log_loss']:.4f} | {d(t['vs_app'])} | {d(t['vs_market'])} | {d(t[ck]) if ck else '–'} |"
                  if t else "– | – | – | – |")
    L.append("\n" + note_ctrl)
    any_r = next(iter(o["results"].values()))
    for split in ["validation", "test"]:
        if any_r[split]:
            L.append(f"\n{split.capitalize()}: {any_r[split]['n']} Spiele, Saisons "
                     f"{', '.join(_lbl(s) for s in any_r[split]['seasons'])}.")
    if not any_r["validation"]:
        L.append("\n**Keine Validierung möglich:** Die erste Saison mit Ausfalldaten wird nur zum Lernen gebraucht, "
                 "danach bleiben nur Test-Saisons. Die Einstellungen unten sind deshalb nicht gewählt, sondern der erste "
                 "Rastereintrag (Voreinstellung). Ein Test nach der festgeschriebenen Regel ist so nicht möglich.")
    L += ["\n## Entscheidung\n"]
    L += [f"- {k}: **{'ja' if v else 'nein'}**" for k, v in o["verdict"].items()]
    L += ["\nRegel: ≥ 0,0005 besser auf der Validierung UND besser im Test. Achtung: Die Validierung umfasst nur "
          "die Saisons mit Ausfalldaten, nicht den ganzen festgeschriebenen Zeitraum.",
          "\nVorbehalt: Ob jede Ausfallmeldung vor Anpfiff bekannt war, ist nicht belegt; ein Gewinn wäre eine Obergrenze. "
          "Gezählt werden Spieler, nicht ihre Bedeutung (Stammspieler vs. Ersatz).",
          "\n## Einstellungen (nur auf Validierung gewählt)\n"]
    L += [f"- **{k}**: {v}" for k, v in o["notes"].items()]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    import sys
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 90)
    print((REPORTS / "injuries_report.md").read_text(encoding="utf-8"))
