import datetime as dt
import sqlite3
from pathlib import Path

import pytest

DB = Path(__file__).resolve().parent.parent / "data" / "bundesliga.db"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="Datenbank noch nicht importiert")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from bundesliga_ai.api import app
    return TestClient(app)


def test_index_and_static(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200


def test_matches_and_market_normalisation(client):
    r = client.get("/api/matches", params={"season": "2024/25"}).json()
    assert len(r["matches"]) == 306
    m = next(x for x in r["matches"] if x["market"])
    s = m["market"]["p_home"] + m["market"]["p_draw"] + m["market"]["p_away"]
    assert s == pytest.approx(1.0)


def test_analysis_has_sources_and_predictions(client):
    mid = client.get("/api/matches", params={"season": "2024/25"}).json()["matches"][0]["match_id"]
    a = client.get(f"/api/matches/{mid}/analysis").json()
    assert len(a["sources"]) >= 1 and a["odds"]
    for p in a["predictions"]:
        assert p["p_home"] + p["p_draw"] + p["p_away"] == pytest.approx(1.0)
    assert client.get("/api/matches/gibt-es-nicht/analysis").status_code == 404


def test_freshness_rule():
    from bundesliga_ai.api import freshness
    c = sqlite3.connect(DB)
    season, first = c.execute("SELECT MAX(season), MIN(kickoff_date) FROM matches WHERE season=(SELECT MAX(season) FROM matches)").fetchone()
    assert freshness(c, dt.date.fromisoformat(first))["stale"] is False   # vor Saisonstart: nichts fehlt
    assert freshness(c, dt.date(2100, 1, 1))["stale"] is True             # alles in der Vergangenheit ohne Ergebnis


def test_status_and_models(client):
    s = client.get("/api/status").json()
    assert s["counts"]["matches"] >= 3060
    assert client.get("/api/models").status_code == 200
