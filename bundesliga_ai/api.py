"""FastAPI-Backend (nur lesend) und Auslieferung der Web-Oberfläche.

Start:  uvicorn bundesliga_ai.api:app --host 0.0.0.0 --port 8000
Dann am PC http://localhost:8000 öffnen, am iPhone http://<IP-des-PCs>:8000 (gleiches WLAN).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("BUNDESLIGA_DB", ROOT / "data" / "bundesliga.db"))
REPORTS = ROOT / "reports"
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Bundesliga AI", version="0.1.0",
              description="Forschungswerkzeug. Keine Wettabgabe, keine Kontoanbindung.")


def con() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise HTTPException(503, "Datenbank fehlt – zuerst `python -m bundesliga_ai.cli import` ausführen.")
    c = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def rows(c, sql, *args) -> list[dict]:
    return [dict(r) for r in c.execute(sql, args)]


def freshness(c, today: dt.date | None = None) -> dict:
    """Daten gelten als veraltet, wenn mehr als zwei vergangene Spiele der laufenden Saison kein Ergebnis haben.

    Bis zu zwei werden toleriert (z. B. abgesagte Spiele, die noch keinen neuen Termin haben).
    """
    today = today or dt.date.today()
    season = c.execute("SELECT MAX(season) FROM matches").fetchone()[0]
    last = c.execute("SELECT MAX(kickoff_date) FROM matches WHERE season=? AND status='finished'", (season,)).fetchone()[0]
    missing = c.execute("SELECT COUNT(*) FROM matches WHERE season=? AND status='scheduled' AND kickoff_date < ?",
                        (season, today.isoformat())).fetchone()[0]
    return {"season": season, "last_result_date": last, "past_matches_without_result": missing,
            "stale": missing > 2, "checked_on": today.isoformat()}


# ------------------------------------------------------------------- Spiele
@app.get("/api/seasons")
def seasons():
    with con() as c:
        return rows(c, "SELECT season, COUNT(*) AS matches, SUM(status='finished') AS finished, "
                       "MIN(kickoff_date) AS first, MAX(kickoff_date) AS last FROM matches GROUP BY season ORDER BY season DESC")


@app.get("/api/matches")
def matches(season: str | None = None, matchday: int | None = None, team: str | None = None,
            model: str = Query("elo+dc-mean-v2", description="Modellversion für die Prognosespalte")):
    with con() as c:
        season = season or c.execute("SELECT MAX(season) FROM matches").fetchone()[0]
        sql = ("SELECT m.match_id, m.season, m.matchday, m.kickoff_date, m.kickoff_utc, m.home_id, th.name AS home, "
               "m.away_id, ta.name AS away, m.home_goals, m.away_goals, m.result, m.status, "
               "p.p_home, p.p_draw, p.p_away, p.model_version, "
               "sp.lambda_home, sp.lambda_away, sp.top_scores, sp.p_over25, "
               "oh.decimal_odds AS odds_h, od.decimal_odds AS odds_d, oa.decimal_odds AS odds_a "
               "FROM matches m JOIN teams th ON th.team_id=m.home_id JOIN teams ta ON ta.team_id=m.away_id "
               "LEFT JOIN predictions p ON p.match_id=m.match_id AND p.model_version=? "
               "LEFT JOIN score_predictions sp ON sp.match_id=m.match_id AND sp.model_version="
               "(SELECT model_version FROM score_predictions ORDER BY created_at DESC LIMIT 1) ")
        for s, al in zip("HDA", ("oh", "od", "oa")):
            sql += (f"LEFT JOIN odds_snapshots {al} ON {al}.match_id=m.match_id AND {al}.bookmaker='Market average' "
                    f"AND {al}.observation='pre-match' AND {al}.selection='{s}' ")
        sql += "WHERE m.season=?"
        args: list = [model, season]
        if matchday is not None:
            sql += " AND m.matchday=?"
            args.append(matchday)
        if team:
            sql += " AND (m.home_id=? OR m.away_id=?)"
            args += [team, team]
        out = rows(c, sql + " ORDER BY m.kickoff_date, m.kickoff_utc, m.match_id", *args)
        for r in out:
            r["market"] = _normalize(r["odds_h"], r["odds_d"], r["odds_a"])
            ts = r.pop("top_scores")
            r["top_score"] = json.loads(ts)[0] if ts else None
        return {"season": season, "model": model, "matches": out}


def _normalize(h, d, a):
    if not all((h, d, a)):
        return None
    inv = [1 / h, 1 / d, 1 / a]
    s = sum(inv)
    return {"p_home": inv[0] / s, "p_draw": inv[1] / s, "p_away": inv[2] / s, "overround": s - 1}


def _form(c, team_id: str, before: str, n: int = 5) -> dict:
    games = rows(c, "SELECT kickoff_date, home_id, away_id, home_goals, away_goals FROM matches "
                    "WHERE status='finished' AND kickoff_date < ? AND (home_id=? OR away_id=?) "
                    "ORDER BY kickoff_date DESC LIMIT ?", before, team_id, team_id, n)
    seq, gf, ga = [], 0, 0
    for g in games:
        home = g["home_id"] == team_id
        f, a = (g["home_goals"], g["away_goals"]) if home else (g["away_goals"], g["home_goals"])
        gf, ga = gf + f, ga + a
        seq.append({"date": g["kickoff_date"], "opponent": g["away_id"] if home else g["home_id"],
                    "venue": "H" if home else "A", "score": f"{f}:{a}", "res": "S" if f > a else "N" if f < a else "U"})
    return {"last": seq, "goals_for": gf, "goals_against": ga}


@app.get("/api/matches/{match_id}/analysis")
def analysis(match_id: str):
    with con() as c:
        m = rows(c, "SELECT m.*, th.name AS home, ta.name AS away FROM matches m JOIN teams th ON th.team_id=m.home_id "
                    "JOIN teams ta ON ta.team_id=m.away_id WHERE match_id=?", match_id)
        if not m:
            raise HTTPException(404, "Spiel nicht gefunden")
        m = m[0]
        odds = rows(c, "SELECT o.bookmaker, o.observation, o.selection, o.decimal_odds, o.observed_at, "
                       "s.source, s.url, s.fetched_at, s.note FROM odds_snapshots o JOIN source_files s USING(source_id) "
                       "WHERE match_id=? ORDER BY o.observation DESC, o.bookmaker", match_id)
        books: dict = {}
        for o in odds:
            b = books.setdefault((o["bookmaker"], o["observation"]), {
                "bookmaker": o["bookmaker"], "observation": o["observation"], "observed_at": o["observed_at"],
                "source": o["source"], "fetched_at": o["fetched_at"], "via_mirror": bool(o["note"])})
            b[o["selection"]] = o["decimal_odds"]
        for b in books.values():
            b["normalized"] = _normalize(b.get("H"), b.get("D"), b.get("A"))
        preds = rows(c, "SELECT model_version, as_of, p_home, p_draw, p_away, created_at FROM predictions "
                        "WHERE match_id=? ORDER BY model_version", match_id)
        sources = rows(c, "SELECT s.source, s.url, s.fetched_at, s.note, o.home_goals, o.away_goals, o.kickoff_local "
                          "FROM match_observations o JOIN source_files s USING(source_id) WHERE match_id=?", match_id)
        issues = rows(c, "SELECT severity, kind, detail FROM data_issues WHERE match_id=?", match_id)
        score = rows(c, "SELECT model_version, lambda_home, lambda_away, top_scores, p_over25 FROM score_predictions "
                        "WHERE match_id=? ORDER BY created_at DESC LIMIT 1", match_id)
        for sc in score:
            sc["top_scores"] = json.loads(sc["top_scores"])
        score = score[0] if score else None
        fresh = freshness(c)
        warn = None
        if m["status"] == "scheduled" and m["season"] == fresh["season"] and fresh["stale"]:
            warn = ("Daten veraltet: vergangene Spiele ohne Ergebnis. Prognosen für dieses Spiel sind deaktiviert, "
                    "bis der Import aktualisiert wurde.")
            preds = []
            score = None
        if m["status"] == "scheduled" and not books:
            warn = (warn + " " if warn else "") + "Keine Quoten für dieses Spiel vorhanden – Marktvergleich deaktiviert."
        return {"match": m, "odds": list(books.values()), "predictions": preds, "score": score, "sources": sources, "issues": issues,
                "form": {"home": _form(c, m["home_id"], m["kickoff_date"]), "away": _form(c, m["away_id"], m["kickoff_date"])},
                "warning": warn}


# ----------------------------------------------------------------- Modelle
@app.get("/api/models")
def models():
    with con() as c:
        return rows(c, "SELECT model_version, COUNT(*) AS predictions, MIN(m.kickoff_date) AS first, "
                       "MAX(m.kickoff_date) AS last, MAX(p.created_at) AS created_at FROM predictions p "
                       "JOIN matches m USING(match_id) GROUP BY model_version ORDER BY model_version")


@app.get("/api/evaluation")
def evaluation():
    f = REPORTS / "evaluation_summary.json"
    if not f.exists():
        raise HTTPException(404, "Noch keine Auswertung – `python -m bundesliga_ai.cli evaluate` ausführen.")
    out = json.loads(f.read_text(encoding="utf-8"))
    calib = REPORTS / "calibration.json"
    out["calibration"] = json.loads(calib.read_text(encoding="utf-8")) if calib.exists() else {}
    exp = REPORTS / "experiments_summary.json"
    if exp.exists():
        e = json.loads(exp.read_text(encoding="utf-8"))
        out["experiments"] = {"n": e["n"], "rows": [
            {"name": n, "val": r["validation"]["log_loss"], "test": r["test"]["log_loss"],
             "baseline": r.get("baseline"), "verdict": r.get("verdict", "Referenz"),
             "d_test": r["test"].get("vs_base")} for n, r in e["results"].items()]}
    return out


@app.get("/api/status")
def status():
    with con() as c:
        return {
            "freshness": freshness(c),
            "sources": rows(c, "SELECT source_id, source, url, official_url, fetched_at, sha256, note FROM source_files ORDER BY source_id"),
            "issues": rows(c, "SELECT severity, kind, COUNT(*) AS n FROM data_issues GROUP BY 1,2 ORDER BY 1,2"),
            "issue_details": rows(c, "SELECT severity, kind, match_id, detail FROM data_issues ORDER BY issue_id DESC LIMIT 50"),
            "counts": rows(c, "SELECT (SELECT COUNT(*) FROM matches) AS matches, (SELECT COUNT(*) FROM odds_snapshots) AS odds, "
                              "(SELECT COUNT(*) FROM predictions) AS predictions")[0],
            "database": {"path": str(DB_PATH), "size_bytes": DB_PATH.stat().st_size,
                         "modified_utc": dt.datetime.fromtimestamp(DB_PATH.stat().st_mtime, dt.timezone.utc).isoformat()},
        }


@app.get("/api/teams")
def teams_list():
    with con() as c:
        return rows(c, "SELECT DISTINCT t.team_id, t.name FROM teams t JOIN matches m ON t.team_id IN (m.home_id, m.away_id) ORDER BY t.name")


# ----------------------------------------------------------------- Oberfläche
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
