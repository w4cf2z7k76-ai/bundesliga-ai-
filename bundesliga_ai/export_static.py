"""Statischer Export der Web-App (z. B. für GitHub Pages).

Schreibt die Oberfläche und alle API-Antworten als JSON-Dateien in einen Ordner.
So läuft die App ohne eigenen Server, direkt am iPhone.

    python -m bundesliga_ai.export_static --out site
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
from pathlib import Path

from . import api


def slug(season: str) -> str:
    return season.replace("/", "-")


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def export(out: Path) -> dict:
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(api.STATIC, out / "static")
    index = (api.STATIC / "index.html").read_text(encoding="utf-8")
    # relative Pfade, damit die App unter https://<user>.github.io/<repo>/ funktioniert
    index = index.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    index = index.replace('href="/manifest.webmanifest"', 'href="manifest.webmanifest"')
    index = index.replace("<script src=", '<script>window.STATIC_MODE = true;</script>\n<script src=', 1)
    (out / "index.html").write_text(index, encoding="utf-8")
    manifest = json.loads((api.STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
    manifest["start_url"] = "./"
    manifest["icons"] = [{**i, "src": i["src"].lstrip("/")} for i in manifest["icons"]]
    dump(out / "manifest.webmanifest", manifest)
    (out / ".nojekyll").write_text("")

    data = out / "data"
    seasons = api.seasons()
    dump(data / "seasons.json", seasons)
    n_analysis = 0
    for s in seasons:
        m = api.matches(season=s["season"], matchday=None, team=None, model="elo+poisson-mean-v1")
        dump(data / "matches" / f"{slug(s['season'])}.json", m)
        for row in m["matches"]:
            dump(data / "analysis" / f"{row['match_id']}.json", api.analysis(row["match_id"]))
            n_analysis += 1
    dump(data / "models.json", api.models())
    try:
        dump(data / "evaluation.json", api.evaluation())
    except Exception:  # noqa: BLE001 – Auswertung optional
        pass
    status = api.status()
    status["exported_at"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    status["database"]["path"] = "statischer Export"
    dump(data / "status.json", status)
    return {"seasons": len(seasons), "analyses": n_analysis}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    print(export(Path(ap.parse_args(argv).out)))


if __name__ == "__main__":
    main()
