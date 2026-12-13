"""Download und unveränderte Archivierung der Rohdaten.

Jede Datei wird mit Abrufzeit (UTC), SHA-256, verwendeter URL und – falls ein
Spiegel benutzt wurde – der offiziellen URL in `source_files` registriert.

Reihenfolge je Datei: offizielle URL zuerst, danach optional ein Spiegel.
Ein Spiegel wird im Importbericht ausdrücklich ausgewiesen.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "bundesliga-ai-research/0.1"


@dataclass
class SourceSpec:
    source: str            # football-data | openfootball | openligadb
    key: str               # z. B. 'D1_2324'
    official_url: str
    mirrors: tuple[str, ...] = ()
    suffix: str = ".csv"


def season_code(start_year: int) -> str:
    """2023 -> '2324' (Football-Data-Schreibweise)."""
    return f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"


def season_label(start_year: int) -> str:
    """2023 -> '2023/24'."""
    return f"{start_year}/{(start_year + 1) % 100:02d}"


def football_data_spec(start_year: int, div: str = "D1") -> SourceSpec:
    code = season_code(start_year)
    return SourceSpec(
        source="football-data",
        key=f"{div}_{code}",
        official_url=f"https://www.football-data.co.uk/mmz4281/{code}/{div}.csv",
        mirrors=(
            # Öffentlicher GitHub-Spiegel unveränderter Football-Data-Dateien (ab 2016/17).
            # Wird nur genutzt, wenn football-data.co.uk nicht erreichbar ist.
            f"https://raw.githubusercontent.com/Mentat-Uran/ScoutFootball_for_World_Cup/main/data/raw/football_data/{code}/{div}.csv",
        ),
    )


def football_data_fixtures_spec() -> SourceSpec:
    """Kommende Spiele aller Ligen mit aktuellen Vorab-Quoten (wird laufend aktualisiert)."""
    return SourceSpec(source="football-data", key="fixtures",
                      official_url="https://www.football-data.co.uk/fixtures.csv")


def openfootball_spec(start_year: int) -> SourceSpec:
    folder = f"{start_year}-{(start_year + 1) % 100:02d}"
    url = f"https://raw.githubusercontent.com/openfootball/football.json/master/{folder}/de.1.json"
    return SourceSpec(source="openfootball", key=f"de1_{folder}", official_url=url, suffix=".json")


def openligadb_spec(start_year: int) -> SourceSpec:
    url = f"https://api.openligadb.de/getmatchdata/bl1/{start_year}"
    return SourceSpec(source="openligadb", key=f"bl1_{start_year}", official_url=url, suffix=".json")


def _download(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _register(con, spec: SourceSpec, path: Path, meta: dict) -> int:
    row = con.execute("SELECT source_id FROM source_files WHERE raw_path=?", (str(path),)).fetchone()
    if row:
        return row[0]
    cur = con.execute(
        "INSERT INTO source_files(source,url,official_url,fetched_at,sha256,raw_path,note) VALUES (?,?,?,?,?,?,?)",
        (spec.source, meta["url"], spec.official_url, meta["fetched_at"], meta["sha256"], str(path), meta.get("note")),
    )
    return cur.lastrowid


def fetch(con, spec: SourceSpec, raw_dir: Path, offline: bool = False) -> int:
    """Lädt eine Datei, archiviert sie unverändert und gibt die source_id zurück.

    offline=True: kein Netzzugriff, die neueste archivierte Datei wird verwendet
    (reproduzierbarer Neuaufbau der Datenbank aus dem Rohdatenarchiv).
    """
    raw_dir = Path(raw_dir) / spec.source
    raw_dir.mkdir(parents=True, exist_ok=True)

    if offline:
        files = sorted(f for f in raw_dir.glob(f"{spec.key}__*{spec.suffix}") if not f.name.endswith(".meta.json"))
        if not files:
            raise FileNotFoundError(f"Keine archivierte Datei für {spec.key} in {raw_dir}")
        path = files[-1]
        meta = json.loads(path.with_suffix(path.suffix + ".meta.json").read_text())
        return _register(con, spec, path, meta)

    errors = []
    for url in (spec.official_url, *spec.mirrors):
        try:
            data = _download(url)
        except Exception as e:  # noqa: BLE001 – jede Fehlerart wird protokolliert
            errors.append(f"{url}: {e}")
            continue
        if len(data) < 50:
            errors.append(f"{url}: leere Antwort")
            continue
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        sha = hashlib.sha256(data).hexdigest()
        same = sorted(raw_dir.glob(f"{spec.key}__*__{sha[:12]}{spec.suffix}"))
        if same:  # identischer Inhalt schon archiviert
            path = same[-1]
            meta = json.loads(path.with_suffix(path.suffix + ".meta.json").read_text())
            return _register(con, spec, path, meta)
        path = raw_dir / f"{spec.key}__{now:%Y%m%dT%H%M%SZ}__{sha[:12]}{spec.suffix}"
        path.write_bytes(data)
        meta = {
            "url": url,
            "official_url": spec.official_url,
            "fetched_at": now.isoformat(),
            "sha256": sha,
            "note": None if url == spec.official_url
            else "Spiegel verwendet; offizielle URL nicht erreichbar: " + "; ".join(errors),
        }
        path.with_suffix(path.suffix + ".meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
        return _register(con, spec, path, meta)
    raise RuntimeError(f"{spec.key} nicht abrufbar:\n  " + "\n  ".join(errors))
