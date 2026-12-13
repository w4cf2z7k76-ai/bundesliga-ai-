"""Zuordnungstabelle Vereinsnamen -> kanonische team_id.

Jede Quelle schreibt Vereine anders (Football-Data: 'Bayern Munich',
openfootball/OpenLigaDB: 'FC Bayern München'). Unbekannte Namen werden nicht
geraten, sondern als Fehler gemeldet und müssen hier ergänzt werden.
"""
from __future__ import annotations

import unicodedata

# team_id: (Anzeigename, [Aliasse aus allen Quellen])
TEAMS: dict[str, tuple[str, list[str]]] = {
    "augsburg": ("FC Augsburg", ["Augsburg", "FC Augsburg"]),
    "bayern": ("FC Bayern München", ["Bayern Munich", "Bayern München", "FC Bayern München", "FC Bayern"]),
    "bielefeld": ("Arminia Bielefeld", ["Bielefeld", "Arminia Bielefeld", "DSC Arminia Bielefeld"]),
    "bochum": ("VfL Bochum", ["Bochum", "VfL Bochum", "VfL Bochum 1848"]),
    "darmstadt": ("SV Darmstadt 98", ["Darmstadt", "SV Darmstadt 98"]),
    "dortmund": ("Borussia Dortmund", ["Dortmund", "Borussia Dortmund"]),
    "frankfurt": ("Eintracht Frankfurt", ["Ein Frankfurt", "Eintracht Frankfurt"]),
    "koeln": ("1. FC Köln", ["FC Koln", "Köln", "1. FC Köln", "1. FC Koeln"]),
    "duesseldorf": ("Fortuna Düsseldorf", ["Fortuna Dusseldorf", "Fortuna Düsseldorf"]),
    "freiburg": ("SC Freiburg", ["Freiburg", "SC Freiburg", "Sport-Club Freiburg"]),
    "gladbach": ("Borussia Mönchengladbach", ["M'gladbach", "Gladbach", "Bor. Mönchengladbach", "Borussia Mönchengladbach"]),
    "fuerth": ("SpVgg Greuther Fürth", ["Greuther Furth", "SpVgg Greuther Fürth", "SpVgg Greuther Fürth 1903"]),
    "hamburg": ("Hamburger SV", ["Hamburg", "Hamburger SV"]),
    "hannover": ("Hannover 96", ["Hannover", "Hannover 96"]),
    "heidenheim": ("1. FC Heidenheim", ["Heidenheim", "1. FC Heidenheim", "1. FC Heidenheim 1846"]),
    "hertha": ("Hertha BSC", ["Hertha", "Hertha BSC", "Hertha Berlin"]),
    "hoffenheim": ("TSG Hoffenheim", ["Hoffenheim", "1899 Hoffenheim", "TSG 1899 Hoffenheim", "TSG Hoffenheim"]),
    "kiel": ("Holstein Kiel", ["Holstein Kiel"]),
    "ingolstadt": ("FC Ingolstadt 04", ["Ingolstadt", "FC Ingolstadt 04"]),
    "leverkusen": ("Bayer 04 Leverkusen", ["Leverkusen", "Bayer Leverkusen", "Bayer 04 Leverkusen"]),
    "mainz": ("1. FSV Mainz 05", ["Mainz", "Mainz 05", "1. FSV Mainz 05", "FSV Mainz 05"]),
    "nuernberg": ("1. FC Nürnberg", ["Nurnberg", "1. FC Nürnberg"]),
    "paderborn": ("SC Paderborn 07", ["Paderborn", "SC Paderborn 07"]),
    "leipzig": ("RB Leipzig", ["RB Leipzig", "RasenBallsport Leipzig"]),
    "schalke": ("FC Schalke 04", ["Schalke 04", "FC Schalke 04"]),
    "stpauli": ("FC St. Pauli", ["St Pauli", "FC St. Pauli", "FC St. Pauli 1910"]),
    "stuttgart": ("VfB Stuttgart", ["Stuttgart", "VfB Stuttgart"]),
    "union": ("1. FC Union Berlin", ["Union Berlin", "1. FC Union Berlin"]),
    "bremen": ("SV Werder Bremen", ["Werder Bremen", "SV Werder Bremen"]),
    "wolfsburg": ("VfL Wolfsburg", ["Wolfsburg", "VfL Wolfsburg"]),
    "elversberg": ("SV 07 Elversberg", ["Elversberg", "SV Elversberg", "SV 07 Elversberg"]),
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s.strip())
    return " ".join(s.split()).casefold()


_ALIAS = {_norm(a): tid for tid, (name, aliases) in TEAMS.items() for a in [name, *aliases]}


class UnknownTeam(KeyError):
    pass


def team_id(name: str) -> str:
    try:
        return _ALIAS[_norm(name)]
    except KeyError:
        raise UnknownTeam(f"Unbekannter Vereinsname: {name!r} – bitte in teams.py ergänzen") from None


def seed(con) -> None:
    con.executemany("INSERT OR REPLACE INTO teams VALUES (?, ?)", [(t, n) for t, (n, _) in TEAMS.items()])
    con.executemany(
        "INSERT OR REPLACE INTO team_aliases VALUES (?, ?)",
        [(a, t) for t, (n, al) in TEAMS.items() for a in sorted({n, *al})],
    )


def ensure_team(con, name: str, strict: bool = True) -> str:
    """Kanonische team_id. strict=False (2. Bundesliga): unbekannte Vereine bekommen eine eigene ID."""
    try:
        return team_id(name)
    except UnknownTeam:
        if strict:
            raise
    import re
    slug = "x-" + re.sub(r"[^a-z0-9]+", "-", _norm(name)).strip("-")
    con.execute("INSERT OR IGNORE INTO teams VALUES (?, ?)", (slug, name.strip()))
    con.execute("INSERT OR IGNORE INTO team_aliases VALUES (?, ?)", (name.strip(), slug))
    return slug
