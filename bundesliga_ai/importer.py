"""Import der Rohdateien in die normalisierte Datenbank.

Football-Data  -> Ergebnisse + 1X2-Quoten (Primärquelle für abgeschlossene Saisons)
openfootball   -> Spielplan, Spieltag, Anstoßzeit, Ergebnisse (Gegenprüfung)
OpenLigaDB     -> Spielplan, Spieltag, Ergebnisse (gleiche Rolle, sobald erreichbar)

Konflikte zwischen Quellen werden nicht still überschrieben, sondern in
`data_issues` protokolliert.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from . import teams
from .sources import season_label

UK = ZoneInfo("Europe/London")       # Football-Data-Anstoßzeiten sind britische Ortszeit
DE = ZoneInfo("Europe/Berlin")
UTC = dt.timezone.utc

# Quotenspalten: (Bookmaker, Beobachtung, [mögliche Präfixe je Saisonformat])
ODDS_COLUMNS = [
    ("Pinnacle", "pre-match", ["PS"]),
    ("Bet365", "pre-match", ["B365"]),
    ("Market average", "pre-match", ["Avg", "BbAv"]),
    ("Market maximum", "pre-match", ["Max", "BbMx"]),
    ("Pinnacle", "closing", ["PSC"]),
    ("Bet365", "closing", ["B365C"]),
    ("Market average", "closing", ["AvgC"]),
    ("Market maximum", "closing", ["MaxC"]),
]


def _now() -> str:
    return dt.datetime.now(UTC).replace(microsecond=0).isoformat()


def issue(con, severity: str, kind: str, detail: str, match_id: str | None = None, source_id: int | None = None):
    con.execute(
        "INSERT INTO data_issues(created_at,severity,kind,match_id,source_id,detail) VALUES (?,?,?,?,?,?)",
        (_now(), severity, kind, match_id, source_id, detail),
    )


def make_match_id(start_year: int, home: str, away: str, league: str = "BL1") -> str:
    return f"{league}-{start_year}-{home}-{away}"


def _result(hg, ag):
    if hg is None or ag is None:
        return None
    return "H" if hg > ag else "A" if hg < ag else "D"


def _parse_fd_date(s: str) -> dt.date:
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return dt.datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Unbekanntes Datumsformat: {s!r}")


def _to_utc(day: dt.date, hhmm: str | None, tz: ZoneInfo) -> str | None:
    if not hhmm:
        return None
    h, m = (int(x) for x in hhmm.strip().split(":")[:2])
    local = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
    return local.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


# ---------------------------------------------------------------- Football-Data
def import_football_data(con, path: Path, source_id: int, start_year: int, observed_at: str | None = None,
                         div: str = "D1") -> dict:
    """observed_at: Abrufzeitpunkt, wenn bekannt (fixtures.csv) – sonst NULL. div: D1 oder D2."""
    league = {"D1": "BL1", "D2": "BL2"}[div]
    table = "matches" if div == "D1" else "matches_bl2"
    text = Path(path).read_bytes().decode("utf-8-sig", errors="replace")
    rows = [r for r in csv.DictReader(io.StringIO(text))
            if (r.get("HomeTeam") or "").strip() and (r.get("Div") or div).strip() == div]
    season = season_label(start_year)
    stats = {"matches": 0, "odds": 0, "invalid_odds": 0}
    for r in rows:
        try:
            strict = div == "D1"
            home, away = teams.ensure_team(con, r["HomeTeam"], strict), teams.ensure_team(con, r["AwayTeam"], strict)
        except teams.UnknownTeam as e:
            issue(con, "error", "unknown_team", str(e), source_id=source_id)
            continue
        mid = make_match_id(start_year, home, away, league)
        day = _parse_fd_date(r["Date"])
        hg, ag = (int(r["FTHG"]), int(r["FTAG"])) if r.get("FTHG", "").strip() else (None, None)
        res = _result(hg, ag)
        if res and r.get("FTR") and r["FTR"].strip() != res:
            issue(con, "error", "result_mismatch", f"FTR={r['FTR']} aber Tore {hg}:{ag}", mid, source_id)
        exists = con.execute(f"SELECT 1 FROM {table} WHERE match_id=?", (mid,)).fetchone()
        if observed_at is not None:
            # fixtures.csv: nur Quoten zu einem bereits bekannten Spiel ergänzen
            if not exists:
                issue(con, "info", "fixture_unknown", "Spiel aus fixtures.csv nicht im Spielplan", mid, source_id)
                continue
        elif exists:
            issue(con, "warning", "duplicate", "Spiel doppelt in Football-Data-Datei", mid, source_id)
            continue
        else:
            con.execute(
                f"INSERT INTO {table}(match_id,season,matchday,kickoff_date,kickoff_utc,home_id,away_id,home_goals,away_goals,result,status,primary_source_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (mid, season, None, day.isoformat(), _to_utc(day, r.get("Time"), UK), home, away, hg, ag, res,
                 "finished" if res else "scheduled", source_id),
            )
            if res:
                stats_vals = [_int(r.get(k)) for k in ("HS", "AS", "HST", "AST", "HC", "AC")]
                if any(v is not None for v in stats_vals):
                    con.execute("INSERT OR REPLACE INTO match_stats VALUES (?,?,?,?,?,?,?,?)", (mid, *stats_vals, source_id))
            if div == "D1":
                con.execute(
                    "INSERT OR REPLACE INTO match_observations VALUES (?,?,?,?,?)",
                    (mid, source_id, hg, ag, f"{day.isoformat()} {r.get('Time') or ''} (UK)".strip()),
                )
            stats["matches"] += 1
            if div == "D2":
                continue  # keine Quoten der 2. Liga speichern
        for book, obs, prefixes in ODDS_COLUMNS:
            for pre in prefixes:
                cols = [f"{pre}{s}" for s in "HDA"]
                if all(c in r for c in cols):
                    break
            else:
                continue
            vals = [_float(r[c]) for c in cols]
            if all(v is None for v in vals):
                continue
            if any(v is None or v <= 1.0 for v in vals):
                issue(con, "warning", "invalid_odds", f"{book} {obs}: {vals}", mid, source_id)
                stats["invalid_odds"] += 1
                continue
            overround = sum(1 / v for v in vals)
            if not book.startswith("Market maximum") and not (0.98 <= overround <= 1.30):
                issue(con, "warning", "implausible_overround", f"{book} {obs}: Summe 1/q = {overround:.3f}", mid, source_id)
            for sel, v in zip("HDA", vals):
                # fixtures.csv ergänzt nur fehlende Quoten und überschreibt keine aus der Saisondatei
                verb = "INSERT OR IGNORE" if observed_at is not None else "INSERT OR REPLACE"
                con.execute(
                    f"{verb} INTO odds_snapshots VALUES (?,?,?,?,?,?,?,?)",
                    (mid, book, "1X2", sel, v, obs, observed_at, source_id),
                )
                stats["odds"] += 1
    return stats


# -------------------------------------------------- generische Spielplanquellen
def _merge_fixture(con, start_year, source_id, home_name, away_name, day, kickoff_utc, matchday, hg, ag, local_desc):
    try:
        home, away = teams.team_id(home_name), teams.team_id(away_name)
    except teams.UnknownTeam as e:
        issue(con, "error", "unknown_team", str(e), source_id=source_id)
        return "error"
    mid = make_match_id(start_year, home, away)
    row = con.execute(
        "SELECT home_goals, away_goals, kickoff_date, kickoff_utc, matchday FROM matches WHERE match_id=?", (mid,)
    ).fetchone()
    res = _result(hg, ag)
    if row is None:
        con.execute(
            "INSERT INTO matches(match_id,season,matchday,kickoff_date,kickoff_utc,home_id,away_id,home_goals,away_goals,result,status,primary_source_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (mid, season_label(start_year), matchday, day.isoformat(), kickoff_utc, home, away, hg, ag, res,
             "finished" if res else "scheduled", source_id),
        )
        con.execute("INSERT OR REPLACE INTO match_observations VALUES (?,?,?,?,?)", (mid, source_id, hg, ag, local_desc))
        return "inserted"
    p_hg, p_ag, p_day, p_utc, p_md = row
    con.execute("INSERT OR REPLACE INTO match_observations VALUES (?,?,?,?,?)", (mid, source_id, hg, ag, local_desc))
    if matchday and not p_md:
        con.execute("UPDATE matches SET matchday=? WHERE match_id=?", (matchday, mid))
    if kickoff_utc and not p_utc and p_day == day.isoformat():
        con.execute("UPDATE matches SET kickoff_utc=? WHERE match_id=?", (kickoff_utc, mid))
    if p_day != day.isoformat():
        issue(con, "info", "date_mismatch", f"Datum Primärquelle {p_day}, diese Quelle {day}", mid, source_id)
    if hg is not None and p_hg is not None and (hg, ag) != (p_hg, p_ag):
        issue(con, "error", "score_conflict", f"Primärquelle {p_hg}:{p_ag}, diese Quelle {hg}:{ag}", mid, source_id)
        return "conflict"
    if hg is not None and p_hg is None:
        con.execute(
            "UPDATE matches SET home_goals=?, away_goals=?, result=?, status='finished' WHERE match_id=?",
            (hg, ag, res, mid),
        )
    return "confirmed" if hg is not None and p_hg is not None else "merged"


def import_openfootball(con, path: Path, source_id: int, start_year: int) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    stats: dict[str, int] = {}
    for m in data["matches"]:
        day = dt.date.fromisoformat(m["date"])
        md = re.search(r"(\d+)", m.get("round", ""))
        sc = m.get("score")
        ft = sc.get("ft") if isinstance(sc, dict) else sc  # ältere Dateien: {"ft": [h, a]}, neuere: [h, a]
        hg, ag = (ft[0], ft[1]) if ft else (None, None)
        k = _merge_fixture(con, start_year, source_id, m["team1"], m["team2"], day,
                           _to_utc(day, m.get("time"), DE), int(md.group(1)) if md else None, hg, ag,
                           f"{m['date']} {m.get('time', '')} (DE)".strip())
        stats[k] = stats.get(k, 0) + 1
    return stats


def import_openligadb(con, path: Path, source_id: int, start_year: int) -> dict:
    """Adapter für https://api.openligadb.de/getmatchdata/bl1/<jahr> (Liste von Spielen)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    stats: dict[str, int] = {}
    for m in data:
        utc = m.get("matchDateTimeUTC")
        kick = dt.datetime.fromisoformat(utc.replace("Z", "+00:00")) if utc else None
        day = kick.astimezone(DE).date() if kick else dt.date.fromisoformat(m["matchDateTime"][:10])
        hg = ag = None
        if m.get("matchIsFinished"):
            final = [r for r in m.get("matchResults") or [] if r.get("resultTypeID") == 2]
            if final:
                hg, ag = final[0]["pointsTeam1"], final[0]["pointsTeam2"]
        k = _merge_fixture(con, start_year, source_id, m["team1"]["teamName"], m["team2"]["teamName"], day,
                           kick.astimezone(UTC).isoformat().replace("+00:00", "Z") if kick else None,
                           (m.get("group") or {}).get("groupOrderID"), hg, ag, m.get("matchDateTime", ""))
        stats[k] = stats.get(k, 0) + 1
    return stats
