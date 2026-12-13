"""SQLite-Datenbank: Schema und Verbindung.

Kernobjekte nach Projektplan (Abschnitt 04), ergänzt um Herkunftstabellen
(source_files, match_observations) und eine Tabelle für Datenprobleme.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_files (
    source_id    INTEGER PRIMARY KEY,
    source       TEXT NOT NULL,          -- football-data | openfootball | openligadb
    url          TEXT NOT NULL,          -- tatsächlich verwendete URL
    official_url TEXT,                   -- offizielle URL der Quelle (falls Spiegel genutzt)
    fetched_at   TEXT NOT NULL,          -- UTC, ISO 8601
    sha256       TEXT NOT NULL,
    raw_path     TEXT NOT NULL,          -- unverändert archivierte Rohdatei
    note         TEXT
);

CREATE TABLE IF NOT EXISTS teams (
    team_id  TEXT PRIMARY KEY,           -- kanonischer Kurzschlüssel, z. B. 'bayern'
    name     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS team_aliases (
    alias    TEXT PRIMARY KEY,
    team_id  TEXT NOT NULL REFERENCES teams(team_id)
);

CREATE TABLE IF NOT EXISTS matches (
    match_id     TEXT PRIMARY KEY,       -- BL1-<saison>-<heim>-<gast>
    season       TEXT NOT NULL,          -- z. B. '2023/24'
    matchday     INTEGER,
    kickoff_date TEXT NOT NULL,          -- lokales Spieldatum (YYYY-MM-DD)
    kickoff_utc  TEXT,                   -- NULL, wenn die Quelle keine Uhrzeit hat
    home_id      TEXT NOT NULL REFERENCES teams(team_id),
    away_id      TEXT NOT NULL REFERENCES teams(team_id),
    home_goals   INTEGER,
    away_goals   INTEGER,
    result       TEXT,                   -- H | D | A | NULL (nicht gespielt)
    status       TEXT NOT NULL,          -- finished | scheduled
    primary_source_id INTEGER REFERENCES source_files(source_id)
);

-- 2. Bundesliga: gleiche Struktur, eigene Tabelle (nur als Modell-Input, z. B. für Aufsteiger)
CREATE TABLE IF NOT EXISTS matches_bl2 (
    match_id TEXT PRIMARY KEY, season TEXT NOT NULL, matchday INTEGER, kickoff_date TEXT NOT NULL, kickoff_utc TEXT,
    home_id TEXT NOT NULL, away_id TEXT NOT NULL, home_goals INTEGER, away_goals INTEGER, result TEXT,
    status TEXT NOT NULL, primary_source_id INTEGER
);

CREATE TABLE IF NOT EXISTS match_stats (
    match_id TEXT PRIMARY KEY,               -- Spiel aus matches oder matches_bl2
    home_shots INTEGER, away_shots INTEGER,
    home_shots_on_target INTEGER, away_shots_on_target INTEGER,
    home_corners INTEGER, away_corners INTEGER,
    source_id INTEGER REFERENCES source_files(source_id)
);

CREATE TABLE IF NOT EXISTS match_observations (
    match_id   TEXT NOT NULL REFERENCES matches(match_id),
    source_id  INTEGER NOT NULL REFERENCES source_files(source_id),
    home_goals INTEGER,
    away_goals INTEGER,
    kickoff_local TEXT,
    PRIMARY KEY (match_id, source_id)
);

CREATE TABLE IF NOT EXISTS odds_snapshots (
    match_id     TEXT NOT NULL REFERENCES matches(match_id),
    bookmaker    TEXT NOT NULL,          -- z. B. 'Pinnacle', 'Bet365', 'Market average'
    market       TEXT NOT NULL,          -- '1X2'
    selection    TEXT NOT NULL,          -- H | D | A
    decimal_odds REAL NOT NULL,
    observation  TEXT NOT NULL,          -- 'pre-match' | 'closing'
    observed_at  TEXT,                   -- NULL = exakter Zeitpunkt unbekannt (siehe Quelle)
    source_id    INTEGER NOT NULL REFERENCES source_files(source_id),
    PRIMARY KEY (match_id, bookmaker, market, selection, observation)
);

CREATE TABLE IF NOT EXISTS features (
    match_id        TEXT NOT NULL,
    as_of           TEXT NOT NULL,
    feature_version TEXT NOT NULL,
    vals            TEXT NOT NULL,       -- JSON
    PRIMARY KEY (match_id, feature_version)
);

CREATE TABLE IF NOT EXISTS predictions (
    match_id      TEXT NOT NULL REFERENCES matches(match_id),
    as_of         TEXT NOT NULL,         -- letzter verwendeter Datenstand
    model_version TEXT NOT NULL,
    p_home REAL NOT NULL, p_draw REAL NOT NULL, p_away REAL NOT NULL,
    created_at    TEXT NOT NULL,
    PRIMARY KEY (match_id, model_version)
);

CREATE TABLE IF NOT EXISTS score_predictions (
    match_id      TEXT NOT NULL REFERENCES matches(match_id),
    model_version TEXT NOT NULL,
    lambda_home   REAL NOT NULL,         -- erwartete Tore Heim
    lambda_away   REAL NOT NULL,         -- erwartete Tore Gast
    top_scores    TEXT NOT NULL,         -- JSON: [[heim, gast, wahrscheinlichkeit], ...]
    p_over25      REAL NOT NULL,         -- P(mehr als 2,5 Tore)
    created_at    TEXT NOT NULL,
    PRIMARY KEY (match_id, model_version)
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    run_id        INTEGER PRIMARY KEY,
    created_at    TEXT NOT NULL,
    split         TEXT NOT NULL,
    model_version TEXT NOT NULL,
    metrics       TEXT NOT NULL,         -- JSON
    data_version  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_issues (
    issue_id   INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    severity   TEXT NOT NULL,            -- info | warning | error
    kind       TEXT NOT NULL,
    match_id   TEXT,
    source_id  INTEGER,
    detail     TEXT NOT NULL
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path))
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con
