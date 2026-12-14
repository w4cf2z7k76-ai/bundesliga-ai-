import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bundesliga_ai import db, evaluate as ev, importer, models, teams

ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------ Quoten
def test_market_probs_example_from_plan():
    # Beispiel aus dem Projektplan (S. 6). Exakt: 47,02 / 26,87 / 26,12 % – der Plan nennt 47,1 % (Rundung).
    p = models.market_probs(np.array([[2.00, 3.50, 3.60]]))
    assert p.sum() == pytest.approx(1.0)
    assert np.round(p[0] * 100, 1).tolist() == [47.0, 26.9, 26.1]


# ------------------------------------------------------------------ Modelle
def test_poisson_1x2_sums_to_one_and_is_symmetric():
    p = models.poisson_1x2(np.array([1.4, 2.0]), np.array([1.4, 0.8]), 10)
    assert np.allclose(p.sum(1), 1)
    assert p[0, 0] == pytest.approx(p[0, 2])
    assert p[1, 0] > p[1, 2]


def test_ordered_logit_probs_valid():
    p = models.ordered_logit_probs(np.linspace(-1, 1, 11), 1.5, 0.2, -0.9)
    assert np.allclose(p.sum(1), 1) and (p > 0).all()
    assert np.all(np.diff(p[:, 0]) > 0)  # stärkeres Heimteam -> höhere Heimsieg-WK


def _synthetic(n_seasons=7, seed=0):
    rng = np.random.default_rng(seed)
    names = [f"t{i}" for i in range(6)]
    strength = rng.normal(0, 0.3, len(names))
    rows, day = [], np.datetime64("2015-08-01")
    for s in range(n_seasons):
        d = day + np.timedelta64(365 * s, "D")
        for rnd in range(2):
            for i, h in enumerate(names):
                for j, a in enumerate(names):
                    if i == j:
                        continue
                    d = d + np.timedelta64(1, "D")
                    hg = rng.poisson(np.exp(0.3 + strength[i] - strength[j]))
                    ag = rng.poisson(np.exp(0.1 + strength[j] - strength[i]))
                    rows.append(dict(season=2015 + s, date=d, home=h, away=a, hg=hg, ag=ag,
                                     result="H" if hg > ag else "A" if hg < ag else "D"))
    return pd.DataFrame(rows)


@pytest.mark.parametrize("model", ["elo", "poisson", "elo-v2"])
def test_no_future_leakage(model):
    """Ein geändertes späteres Ergebnis darf frühere Prognosen nicht verändern."""
    df = _synthetic()
    df2 = df.copy()
    cut = len(df) - 20
    df2.loc[cut:, ["hg", "ag", "result"]] = [9, 0, "H"]
    run = {"elo": lambda d: models.predict_elo(d, 2019, models.EloParams()),
           "elo-v2": lambda d: models.predict_elo(d, 2019, models.EloParams(mov=True, k_home=5)),
           "poisson": lambda d: models.predict_poisson(d, 2019, models.PoissonParams(window_days=2000))}[model]
    a, b = run(df), run(df2)
    same_day_or_later = df["date"] >= df.loc[cut, "date"]
    m = ~same_day_or_later.to_numpy() & ~np.isnan(a).any(1)
    assert m.sum() > 50
    assert np.allclose(a[m], b[m])
    assert np.allclose(a[~np.isnan(a).any(1)].sum(1), 1)


def test_grouped_bootstrap_zero_difference():
    d, lo, hi = ev.grouped_bootstrap_diff(np.ones(50), np.ones(50), np.repeat(np.arange(10), 5), n_boot=200)
    assert d == lo == hi == 0


# ------------------------------------------------------------------ Import
def test_unknown_team_is_rejected():
    with pytest.raises(teams.UnknownTeam):
        teams.team_id("FC Phantasie")
    assert teams.team_id("M'gladbach") == teams.team_id("Borussia Mönchengladbach")


CSV = """Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,AvgH,AvgD,AvgA,PSH,PSD,PSA
D1,22/08/2025,19:30,Bayern Munich,RB Leipzig,6,0,H,1.30,6.00,8.50,1.31,6.2,9.0
D1,23/08/2025,14:30,Ein Frankfurt,Werder Bremen,4,1,H,1.85,3.90,4.00,1.0,3.9,4.1
"""


def test_import_football_data_and_cross_check(tmp_path):
    con = db.connect(tmp_path / "t.db")
    teams.seed(con)
    p = tmp_path / "D1.csv"
    p.write_text(CSV)
    con.execute("INSERT INTO source_files VALUES (1,'football-data','x',NULL,'t','s',?,NULL)", (str(p),))
    st = importer.import_football_data(con, p, 1, 2025)
    assert st["matches"] == 2 and st["invalid_odds"] == 1          # PSH=1.0 ist ungültig
    r = con.execute("SELECT kickoff_utc, result FROM matches WHERE match_id='BL1-2025-bayern-leipzig'").fetchone()
    assert r == ("2025-08-22T18:30:00Z", "H")                       # UK-Zeit (BST) -> UTC

    oldb = [{"matchDateTimeUTC": "2025-08-22T18:30:00Z", "matchDateTime": "2025-08-22T20:30:00",
             "matchIsFinished": True, "group": {"groupOrderID": 1},
             "team1": {"teamName": "FC Bayern München"}, "team2": {"teamName": "RB Leipzig"},
             "matchResults": [{"resultTypeID": 1, "pointsTeam1": 3, "pointsTeam2": 0},
                              {"resultTypeID": 2, "pointsTeam1": 6, "pointsTeam2": 1}]}]
    q = tmp_path / "oldb.json"
    q.write_text(json.dumps(oldb))
    con.execute("INSERT INTO source_files VALUES (2,'openligadb','y',NULL,'t','s2',?,NULL)", (str(q),))
    st = importer.import_openligadb(con, q, 2, 2025)
    assert st == {"conflict": 1}                                    # 6:0 vs. 6:1 wird gemeldet, nicht überschrieben
    assert con.execute("SELECT matchday, away_goals FROM matches WHERE match_id='BL1-2025-bayern-leipzig'").fetchone() == (1, 0)


# ------------------------------------------------------- Abnahme Datenbasis
DB = ROOT / "data" / "bundesliga.db"


@pytest.mark.skipif(not DB.exists(), reason="Datenbank noch nicht importiert")
def test_database_acceptance():
    con = sqlite3.connect(DB)
    rows = con.execute("SELECT season, COUNT(*), SUM(status='finished') FROM matches "
                       "WHERE season < '2026' GROUP BY season").fetchall()
    assert rows and all(n == 306 and fin == 306 for _, n, fin in rows)
    assert con.execute("SELECT COUNT(*) FROM data_issues WHERE kind='score_conflict'").fetchone()[0] == 0


def test_fixtures_add_odds_only_for_known_matches(tmp_path):
    con = db.connect(tmp_path / "t.db")
    teams.seed(con)
    con.execute("INSERT INTO source_files VALUES (1,'openfootball','x',NULL,'t','s','p',NULL)")
    con.execute("INSERT INTO matches VALUES ('BL1-2026-bayern-leipzig','2026/27',5,'2026-10-10',NULL,'bayern','leipzig',NULL,NULL,NULL,'scheduled',1)")
    p = tmp_path / "fixtures.csv"
    p.write_text("Div,Date,Time,HomeTeam,AwayTeam,AvgH,AvgD,AvgA\n"
                 "D1,10/10/2026,15:30,Bayern Munich,RB Leipzig,1.40,5.0,7.0\n"
                 "D1,11/10/2026,15:30,Dortmund,Mainz,1.50,4.5,6.0\n"
                 "E0,10/10/2026,15:00,Arsenal,Chelsea,2.0,3.4,3.8\n")
    con.execute("INSERT INTO source_files VALUES (2,'football-data','f',NULL,'2026-10-08T10:00:00+00:00','s2',?,NULL)", (str(p),))
    st = importer.import_football_data(con, p, 2, 2026, observed_at="2026-10-08T10:00:00+00:00")
    assert st["matches"] == 0 and st["odds"] == 3
    assert con.execute("SELECT DISTINCT observed_at FROM odds_snapshots").fetchall() == [("2026-10-08T10:00:00+00:00",)]
    assert con.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 1   # unbekanntes Spiel wird nicht angelegt


def test_score_summary_consistent_with_1x2():
    s = models.score_summary(1.8, 0.9, top=5)
    assert len(s["top_scores"]) == 5
    probs = [p for _, _, p in s["top_scores"]]
    assert probs == sorted(probs, reverse=True)
    m = models.score_matrix(1.8, 0.9)
    assert m.sum() == pytest.approx(1.0)
    p1x2 = models.poisson_1x2(np.array([1.8]), np.array([0.9]), 10)[0]
    assert np.tril(m, -1).sum() == pytest.approx(p1x2[0])   # Heimsiege stimmen mit 1X2 überein
    assert 0 < s["p_over25"] < 1


def test_fixtures_do_not_overwrite_existing_odds(tmp_path):
    con = db.connect(tmp_path / "t.db")
    teams.seed(con)
    p = tmp_path / "D1.csv"
    p.write_text("Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,AvgH,AvgD,AvgA\n"
                 "D1,12/12/2026,15:30,Dortmund,Augsburg,4,2,H,1.50,4.5,6.0\n")
    con.execute("INSERT INTO source_files VALUES (1,'football-data','x',NULL,'t','s',?,NULL)", (str(p),))
    importer.import_football_data(con, p, 1, 2026)
    f = tmp_path / "fixtures.csv"
    f.write_text("Div,Date,Time,HomeTeam,AwayTeam,AvgH,AvgD,AvgA\nD1,12/12/2026,15:30,Dortmund,Augsburg,1.70,4.0,5.0\n")
    con.execute("INSERT INTO source_files VALUES (2,'football-data','f',NULL,'t2','s2',?,NULL)", (str(f),))
    importer.import_football_data(con, f, 2, 2026, observed_at="2026-12-10T05:00:00+00:00")
    assert con.execute("SELECT decimal_odds FROM odds_snapshots WHERE selection='H'").fetchone()[0] == 1.50


def test_dixon_coles_reduces_to_poisson_and_sums_to_one():
    lh, la = np.array([1.6, 0.8]), np.array([1.1, 2.0])
    assert np.allclose(models.dixon_coles_1x2(lh, la, 0.0), models.poisson_1x2(lh, la, 10))
    p = models.dixon_coles_1x2(lh, la, -0.15)
    assert np.allclose(p.sum(1), 1)
    # negatives rho erhöht die Remis-Wahrscheinlichkeit (mehr 0:0 und 1:1)
    assert (p[:, 1] > models.poisson_1x2(lh, la, 10)[:, 1]).all()
    m = models.score_matrix(1.6, 1.1, rho=-0.15)
    assert np.isclose(m.sum(), 1) and np.isclose(np.trace(m), p[0, 1], atol=1e-9)


def test_elo_v2_flags_off_equals_v1():
    df = _synthetic()
    a = models.elo_ratings_walkforward(df, models.EloParams(k=20, home_adv=80))
    b = models.elo_ratings_walkforward(df, models.EloParams(k=20, home_adv=80, mov=False, k_home=0.0))
    assert np.allclose(a, b, equal_nan=True)


def test_shot_blend_uses_only_previous_seasons():
    import pandas as pd
    df = pd.DataFrame({"season": [2016, 2016, 2017], "hg": [1.0, 2.0, 1.0], "ag": [0.0, 1.0, 1.0],
                       "hst": [4.0, 6.0, 5.0], "ast": [2.0, 3.0, 4.0]})
    th, _ = models.blended_goals(df, 0.5)
    df2 = df.copy(); df2.loc[2, ["hg", "hst"]] = [9.0, 1.0]
    th2, _ = models.blended_goals(df2, 0.5)
    assert np.allclose(th[:2], th2[:2])   # spätere Saison ändert frühere Zielwerte nicht


# ------------------------------------------------------------ Phase 3: Markt als Eingabe
def test_market_power_sums_to_one_and_shifts_toward_favourite():
    from bundesliga_ai import market_blend as mb
    odds = np.array([[1.50, 4.20, 6.50], [np.nan, 3.0, 3.0]])
    p = mb.market_power(odds)
    assert p[0].sum() == pytest.approx(1.0)
    assert p[0, 0] > models.market_probs(odds[:1])[0, 0]   # Potenz-Methode nimmt dem Außenseiter mehr Marge
    assert np.isnan(p[1]).all()


def test_loglinear_identity_returns_market():
    from bundesliga_ai import market_blend as mb
    pm = np.array([[0.5, 0.3, 0.2]])
    pa = np.array([[0.2, 0.3, 0.5]])
    p = mb.loglinear_probs(np.log(pm), np.log(pa), [1.0, 0.0, 0.0, 0.0])
    assert np.allclose(p, pm)


# ------------------------------------------------------------ Phase 4: Ausfälle
def test_injury_adjust_zero_weights_returns_base():
    from bundesliga_ai import injuries as inj
    base = np.array([[0.5, 0.3, 0.2], [0.2, 0.3, 0.5]])
    X = np.array([[2.0], [-1.0]])
    p = inj.adjust_probs(np.log(base), X, np.zeros(3))
    assert np.allclose(p, base)
    p2 = inj.adjust_probs(np.log(base), X, np.array([-0.2, 0.0, 0.0]))   # mehr Heim-Ausfälle -> Heimsieg unwahrscheinlicher
    assert p2[0, 0] < base[0, 0] and p2[0, 2] > base[0, 2]


def test_injury_absences_counted_per_side(tmp_path, monkeypatch):
    import json
    from bundesliga_ai import injuries as inj
    monkeypatch.setattr(inj, "RAW", tmp_path)
    fx = {"errors": [], "paging": {"current": 1, "total": 1}, "response": [
        {"fixture": {"id": 1}, "teams": {"home": {"id": 157, "name": "Bayern München"},
                                         "away": {"id": 165, "name": "Borussia Dortmund"}}}]}
    injs = {"errors": [], "paging": {"current": 1, "total": 1}, "response": [
        {"player": {"id": 1, "type": "Missing Fixture"}, "team": {"id": 157}, "fixture": {"id": 1}},
        {"player": {"id": 2, "type": "Missing Fixture"}, "team": {"id": 157}, "fixture": {"id": 1}},
        {"player": {"id": 2, "type": "Missing Fixture"}, "team": {"id": 157}, "fixture": {"id": 1}},   # doppelt
        {"player": {"id": 3, "type": "Questionable"}, "team": {"id": 165}, "fixture": {"id": 1}},
        {"player": {"id": 4, "type": "Missing Fixture"}, "team": {"id": 165}, "fixture": {"id": 99}}]}
    (tmp_path / "fixtures_league-78_season-2023__20261214T000000Z__x.json").write_text(json.dumps(fx))
    (tmp_path / "injuries_league-78_season-2023__20261214T000000Z__x.json").write_text(json.dumps(injs))
    df, unknown = inj.load_absences([2023])
    assert unknown == []
    r = df.iloc[0]
    assert (r.home, r.away, r.miss_h, r.miss_a, r.q_h, r.q_a) == ("bayern", "dortmund", 2, 0, 0, 1)


def test_injury_fetch_without_key_makes_no_calls(tmp_path, monkeypatch):
    from bundesliga_ai import injuries as inj
    monkeypatch.setattr(inj, "RAW", tmp_path)
    monkeypatch.delenv("API_FOOTBALL_KEY", raising=False)
    info = inj.fetch_all([2023], 5)
    assert info["calls_used"] == 0


def test_injury_weights_use_previous_season_minutes(tmp_path, monkeypatch):
    import json
    from bundesliga_ai import injuries as inj
    monkeypatch.setattr(inj, "RAW", tmp_path)
    def put(name, s, resp):
        (tmp_path / f"{name}_league-78_season-{s}__20261214T000000Z__x.json").write_text(
            json.dumps({"errors": [], "paging": {"current": 1, "total": 1}, "response": resp}))
    for s in (2022, 2023):
        put("fixtures", s, [{"fixture": {"id": s}, "teams": {"home": {"id": 157, "name": "Bayern München"},
                                                             "away": {"id": 165, "name": "Borussia Dortmund"}}}])
        put("injuries", s, [{"player": {"id": 1, "type": "Missing Fixture"}, "team": {"id": 157}, "fixture": {"id": s}},
                            {"player": {"id": 2, "type": "Missing Fixture"}, "team": {"id": 165}, "fixture": {"id": s}}])
    # Spieler 1: Stammspieler 2022, 2023 kaum gespielt; Spieler 2 nur 2023 (Neuzugang aus Sicht 2023 nicht)
    def players(s, team, resp):
        (tmp_path / f"players_season-{s}_team-{team}__20261214T000000Z__x.json").write_text(
            json.dumps({"errors": [], "paging": {"current": 1, "total": 1}, "response": resp}))
    players(2022, 157, [{"player": {"id": 1}, "statistics": [{"league": {"id": 78}, "games": {"minutes": 2754}}]}])
    players(2022, 165, [{"player": {"id": 9}, "statistics": [{"league": {"id": 78}, "games": {"minutes": 100}}]}])
    players(2023, 157, [{"player": {"id": 1}, "statistics": [{"league": {"id": 78}, "games": {"minutes": 90}}]}])
    players(2023, 165, [{"player": {"id": 2}, "statistics": [{"league": {"id": 78}, "games": {"minutes": 3000}}]}])
    df, _ = inj.load_absences([2022, 2023])
    r23 = df[df.season == 2023].iloc[0]
    assert r23.w_h == pytest.approx(0.9)                 # 2023 nutzt Minuten aus 2022, nicht aus 2023
    assert r23.w_a == pytest.approx(inj.NEW_PLAYER_WEIGHT)
    assert (r23.reg_h, r23.reg_a) == (1, 0)
