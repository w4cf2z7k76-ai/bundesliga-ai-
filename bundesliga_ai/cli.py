"""Kommandozeile.

    python -m bundesliga_ai.cli import            # Daten laden, archivieren, Datenbank neu aufbauen
    python -m bundesliga_ai.cli import --offline  # nur aus dem Rohdatenarchiv neu aufbauen
    python -m bundesliga_ai.cli evaluate          # Modelle walk-forward trainieren und testen
    python -m bundesliga_ai.cli predict           # Prognosen für die laufende Saison
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import db, evaluate as ev, importer, models, sources, teams

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "bundesliga.db"
RAW_DIR = ROOT / "data" / "raw"
REPORTS = ROOT / "reports"
FIRST_SEASON, LAST_COMPLETE, CURRENT = 2016, 2025, 2026


DC_MODEL = "dixon-coles-v1"
APP_MODEL = "elo+dc-mean-v2"     # in der App angezeigt; Wahl begründet in reports/experiments_report.md


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


# ====================================================================== import
def cmd_import(args) -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = db.connect(DB_PATH)
    teams.seed(con)
    log = []
    for y in range(args.first, CURRENT + 1):
        steps = [(sources.football_data_spec(y), importer.import_football_data),
                 (sources.football_data_spec(y, "D2"), "D2")]
        if y == CURRENT:
            # laufende Saison: OpenLigaDB (aktuell gepflegt) vor openfootball, danach Quoten kommender Spiele
            steps.append((sources.openligadb_spec(y), importer.import_openligadb))
        steps.append((sources.openfootball_spec(y), importer.import_openfootball))
        if y == CURRENT:
            steps.append((sources.football_data_fixtures_spec(), "fixtures"))
        for spec, fn in steps:
            try:
                sid = sources.fetch(con, spec, RAW_DIR, offline=args.offline)
            except Exception as e:  # noqa: BLE001
                importer.issue(con, "warning" if y == CURRENT else "error", "source_unavailable", f"{spec.key}: {e}")
                log.append((y, spec.source, None, "nicht verfügbar"))
                continue
            path, fetched = con.execute("SELECT raw_path, fetched_at FROM source_files WHERE source_id=?", (sid,)).fetchone()
            if fn == "D2":
                stats = importer.import_football_data(con, Path(path), sid, y, div="D2")
            elif fn == "fixtures":
                stats = importer.import_football_data(con, Path(path), sid, y, observed_at=fetched)
            else:
                stats = fn(con, Path(path), sid, y)
            log.append((y, spec.source, sid, stats))
            print(f"{sources.season_label(y)} {spec.source:14s} {stats}")
        con.commit()
    report = import_report(con, log)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "import_report.md").write_text(report, encoding="utf-8")
    print(f"\nDatenbank: {DB_PATH}\nBericht:   {REPORTS / 'import_report.md'}")


def import_report(con, log) -> str:
    q = lambda sql, *a: con.execute(sql, a).fetchall()  # noqa: E731
    L = ["# Importbericht", "", f"Erstellt: {now_utc()} (UTC)", ""]
    L += ["## Quellen", "", "| ID | Quelle | Abruf (UTC) | SHA-256 | URL | Hinweis |", "|---|---|---|---|---|---|"]
    for sid, src, url, off, at, sha, note in q(
            "SELECT source_id,source,url,official_url,fetched_at,sha256,note FROM source_files ORDER BY source_id"):
        hint = "Spiegel statt offizieller Quelle" if note else ""
        L.append(f"| {sid} | {src} | {at} | `{sha[:12]}` | {url} | {hint} |")
    L += ["", "## Saisons", "",
          "| Saison | Spiele | gespielt | erwartet | Quoten Ø vorab | Pinnacle vorab | Ø Schluss | Gegenprüfung bestätigt | Konflikte |",
          "|---|---|---|---|---|---|---|---|---|"]
    for (season,) in q("SELECT DISTINCT season FROM matches ORDER BY season"):
        n, fin = q("SELECT COUNT(*), SUM(status='finished') FROM matches WHERE season=?", season)[0]
        cov = {}
        for book, obs in [("Market average", "pre-match"), ("Pinnacle", "pre-match"), ("Market average", "closing")]:
            cov[(book, obs)] = q("SELECT COUNT(DISTINCT o.match_id) FROM odds_snapshots o JOIN matches m USING(match_id)"
                                 " WHERE m.season=? AND bookmaker=? AND observation=?", season, book, obs)[0][0]
        conf = q("SELECT COUNT(*) FROM data_issues i JOIN matches m USING(match_id) WHERE m.season=? AND kind='score_conflict'", season)[0][0]
        confirmed = q("SELECT COUNT(*) FROM matches m WHERE season=? AND status='finished' AND "
                      "(SELECT COUNT(DISTINCT source_id) FROM match_observations o WHERE o.match_id=m.match_id AND o.home_goals IS NOT NULL) >= 2",
                      season)[0][0]
        L.append(f"| {season} | {n} | {fin or 0} | 306 | {cov[('Market average','pre-match')]} | "
                 f"{cov[('Pinnacle','pre-match')]} | {cov[('Market average','closing')]} | {confirmed} | {conf} |")
    L += ["", "## Datenprobleme", ""]
    rows = q("SELECT severity, kind, COUNT(*) FROM data_issues GROUP BY 1,2 ORDER BY 1,2")
    if not rows:
        L.append("Keine.")
    else:
        L += ["| Schwere | Art | Anzahl |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in rows]
        L += ["", "Details (max. 40):", ""]
        for sev, kind, mid, det in q("SELECT severity,kind,match_id,detail FROM data_issues ORDER BY severity='info', issue_id LIMIT 40"):
            L.append(f"- **{sev}** {kind} {mid or ''}: {det.splitlines()[0][:200]}")
    cur = sources.season_label(CURRENT)
    last = q("SELECT MAX(kickoff_date) FROM matches WHERE season=? AND status='finished'", cur)[0][0]
    nxt = q("SELECT MIN(kickoff_date) FROM matches WHERE season=? AND status='scheduled'", cur)[0][0]
    L += ["", f"## Laufende Saison {cur}", "",
          f"Letztes Ergebnis in den Daten: **{last}**, nächstes offenes Spiel laut Spielplan: **{nxt}**.",
          "Liegt zwischen beiden mehr als eine Woche, sind die Quellen nicht aktuell; Prognosen für kommende",
          "Spiele werden dann nicht erstellt (Warnung statt Schätzung, siehe Projektplan Abschnitt 06).", "",
          "Hinweis: Football-Data enthält keine Tipico-Quoten. Der Marktvergleich nutzt den Durchschnitt",
          "mehrerer Anbieter und Pinnacle. Tipico-spezifische Aussagen bleiben offen."]
    return "\n".join(L) + "\n"


# ==================================================================== evaluate
_SHOTS = ("s.home_shots AS hs, s.away_shots AS as_, s.home_shots_on_target AS hst, s.away_shots_on_target AS ast")


def _base_frame(con, table: str) -> pd.DataFrame:
    df = pd.read_sql_query(
        f"SELECT m.match_id, m.season, m.kickoff_date, m.home_id AS home, m.away_id AS away, m.home_goals AS hg, "
        f"m.away_goals AS ag, m.result, {_SHOTS} FROM {table} m LEFT JOIN match_stats s USING(match_id) "
        "ORDER BY m.kickoff_date, m.match_id", con)
    df["season"] = df["season"].str[:4].astype(int)
    df["date"] = pd.to_datetime(df["kickoff_date"]).to_numpy().astype("datetime64[D]")
    return df


def load_bl2(con) -> pd.DataFrame:
    """2. Bundesliga – nur als zusätzliche Trainingsdaten, nie bewertet."""
    return _base_frame(con, "matches_bl2").reset_index(drop=True)


def load_frame(con) -> pd.DataFrame:
    df = _base_frame(con, "matches")
    for book, obs, tag in [("Market average", "pre-match", "avg"), ("Pinnacle", "pre-match", "ps"),
                           ("Market average", "closing", "avgc"), ("Pinnacle", "closing", "psc")]:
        o = pd.read_sql_query("SELECT match_id, selection, decimal_odds FROM odds_snapshots WHERE bookmaker=? AND observation=?",
                              con, params=(book, obs)).pivot(index="match_id", columns="selection", values="decimal_odds")
        o = o.reindex(columns=list("HDA")).add_prefix(f"{tag}_")
        df = df.merge(o, left_on="match_id", right_index=True, how="left")
    return df.reset_index(drop=True)


def data_version(con) -> str:
    shas = [r[0] for r in con.execute("SELECT sha256 FROM source_files ORDER BY sha256")]
    return hashlib.sha256("".join(shas).encode()).hexdigest()[:12]


def cmd_evaluate(args) -> None:
    con = db.connect(DB_PATH)
    df = load_frame(con)
    hist = df[df["season"] <= LAST_COMPLETE].reset_index(drop=True)
    y = models.outcome_index(hist["result"]).astype(int)
    val, test = ev.split_mask(hist, "validation"), ev.split_mask(hist, "test")
    first_pred = ev.SPLITS["validation"][0]

    # ---- Parameterwahl nur auf Validierung
    print("Elo-Raster …")
    elo_grid = []
    for k, h, r, mov, kh in itertools.product([5, 10, 15, 20], [60, 80, 100], [0.1, 0.2, 0.33],
                                              [False, True], [0.0, 5.0, 10.0]):
        p = models.EloParams(k=k, home_adv=h, regress=r, mov=mov, k_home=kh)
        pr = models.predict_elo(hist, first_pred, p)
        elo_grid.append((ev.metrics(pr[val], y[val])["log_loss"], p))
    elo_best = min(elo_grid, key=lambda t: t[0])[1]
    print("Poisson-Raster …")
    poi_grid = []
    for xi, l2 in itertools.product([0.0005, 0.001, 0.002, 0.004], [1.0, 4.0, 8.0]):
        p = models.PoissonParams(xi=xi, l2=l2)
        pr = models.predict_poisson(hist, first_pred, p)
        poi_grid.append((ev.metrics(pr[val], y[val])["log_loss"], p))
    poi_best = min(poi_grid, key=lambda t: t[0])[1]

    preds = {
        "league-baseline-v1": models.predict_league_baseline(hist, first_pred),
        elo_best.version: models.predict_elo(hist, first_pred, elo_best),
        poi_best.version: None,  # unten zusammen mit den erwarteten Toren berechnet
        "market-avg-prematch": models.market_probs(hist[["avg_H", "avg_D", "avg_A"]].to_numpy()),
        "market-pinnacle-prematch": models.market_probs(hist[["ps_H", "ps_D", "ps_A"]].to_numpy()),
        "market-avg-closing (Referenz)": models.market_probs(hist[["avgc_H", "avgc_D", "avgc_A"]].to_numpy()),
    }
    poi_p, poi_lam = models.predict_poisson(hist, first_pred, poi_best, return_lambdas=True)
    preds[poi_best.version] = poi_p
    # Dixon-Coles: ρ je Saison nur aus Vorsaisons
    preds[DC_MODEL], rhos = models.predict_dixon_coles(hist, poi_lam, first_pred)
    ok_l = ~np.isnan(poi_lam).any(1)
    rho_next = models.fit_rho(poi_lam[ok_l, 0], poi_lam[ok_l, 1], hist["hg"].to_numpy()[ok_l], hist["ag"].to_numpy()[ok_l])
    rho_row = hist["season"].map(rhos).fillna(0.0).to_numpy()
    # App-Modell: Mittel aus Elo und Dixon-Coles (Gewicht fest 50/50, nicht optimiert)
    preds[APP_MODEL] = (preds[elo_best.version] + preds[DC_MODEL]) / 2

    dv = data_version(con)
    created = now_utc()
    core = ["league-baseline-v1", elo_best.version, poi_best.version, DC_MODEL, "market-avg-prematch", APP_MODEL]
    results = {}
    for split, mask in [("validation", val), ("test", test)]:
        ok = mask.copy()
        for name in core:
            ok &= ~np.isnan(preds[name]).any(1)
        results[split] = {"mask": ok, "rows": {}}
        for name, p in preds.items():
            # Referenzquoten (Pinnacle, Schlussquoten) fehlen teilweise: eigene Teilmenge, n wird ausgewiesen
            m_ok = ok & ~np.isnan(p).any(1)
            m = ev.metrics(p[m_ok], y[m_ok])
            results[split]["rows"][name] = m
            con.execute("INSERT INTO evaluation_runs(created_at,split,model_version,metrics,data_version) VALUES (?,?,?,?,?)",
                        (created, split, name, json.dumps(m), dv))

    # Prognosen speichern
    con.execute("DELETE FROM predictions")
    for name, p in preds.items():
        ok = ~np.isnan(p).any(1)
        con.executemany("INSERT INTO predictions VALUES (?,?,?,?,?,?,?)",
                        [(mid, "pre-match", name, *map(float, row), created)
                         for mid, row in zip(hist["match_id"][ok], p[ok])])
    store_scores(con, list(hist["match_id"]), poi_lam, poi_best.version, created, rho_row)
    con.commit()
    score_eval = evaluate_scores(hist, poi_lam, test, rho_row)

    # Bootstrap: Unterschied zum Markt (Test)
    tm = results["test"]["mask"]
    week = pd.to_datetime(hist["date"]).dt.strftime("%G-%V").to_numpy()[tm]
    ref = ev.per_match_scores(preds["market-avg-prematch"][tm], y[tm])["log_loss"]
    boot = {}
    for name, p in preds.items():
        if name == "market-avg-prematch":
            continue
        sub = ~np.isnan(p[tm]).any(1)
        boot[name] = ev.grouped_bootstrap_diff(ev.per_match_scores(p[tm][sub], y[tm][sub])["log_loss"], ref[sub], week[sub])
    per_season = {}
    for s in range(ev.SPLITS["test"][0], ev.SPLITS["test"][1] + 1):
        sm = tm & (hist["season"] == s).to_numpy()
        per_season[s] = {n: ev.metrics(p[sm & ~np.isnan(p).any(1)], y[sm & ~np.isnan(p).any(1)])["log_loss"]
                         for n, p in preds.items()}
    calib = {n: ev.calibration_table(preds[n][tm], y[tm]) for n in [APP_MODEL, elo_best.version, "market-avg-prematch"]}

    report = eval_report(results, boot, per_season, calib, elo_grid, poi_grid, elo_best, poi_best, dv, created)
    se = score_eval
    report += ("\n## Tor-Prognose (Poisson, Test)\n\n"
               f"- Wahrscheinlichstes Ergebnis exakt getroffen: {se['exact_score_hit_rate']:.1%} "
               f"(Vergleich: immer {se['baseline_score']} tippen: {se['exact_score_hit_rate_baseline']:.1%})\n"
               f"- Mittlere Abweichung der erwarteten Tore je Team: {se['goals_mae']:.2f} "
               f"(Ligamittel: {se['goals_mae_baseline']:.2f})\n"
               f"- Über 2,5 Tore: vorhergesagt {se['over25_predicted']:.1%}, beobachtet {se['over25_observed']:.1%}, "
               f"Brier {se['over25_brier']:.3f}\n")
    (REPORTS / "evaluation_report.md").write_text(report, encoding="utf-8")
    (REPORTS / "calibration.json").write_text(json.dumps(
        {n: t.assign(bin=t["bin"].astype(str)).to_dict("records") for n, t in calib.items()}, indent=2), encoding="utf-8")
    summary = {"created": created, "data_version": dv,
               "chosen": {"elo": vars(elo_best), "poisson": vars(poi_best),
                          "elo_version": elo_best.version, "poisson_version": poi_best.version,
                          "rho_by_season": {str(k): v for k, v in rhos.items()}, "rho_next": rho_next,
                          "app_model": APP_MODEL},
               "score_test": score_eval,
               "per_season_test_log_loss": {str(k): v for k, v in per_season.items()},
               "splits": {k: {"n": int(v["mask"].sum()), "rows": v["rows"]} for k, v in results.items()},
               "bootstrap_vs_market_test": boot}
    (REPORTS / "evaluation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(report)


def eval_report(results, boot, per_season, calib, elo_grid, poi_grid, elo_best, poi_best, dv, created) -> str:
    L = ["# Auswertung Basismodelle", "", f"Erstellt: {created} (UTC) · Datenstand: `{dv}`", "",
         "Zeitliche Aufteilung: Training 2016/17–2018/19, Validierung 2019/20–2022/23, "
         "gesperrter Test 2023/24–2025/26. Parameter wurden nur auf der Validierung gewählt.", ""]
    for split in ["validation", "test"]:
        n = int(results[split]["mask"].sum())
        L += [f"## {'Validierung' if split == 'validation' else 'Test'} ({n} Spiele)", "",
              "| Modell | n | Log Loss | Brier | RPS | Accuracy |", "|---|---|---|---|---|---|"]
        for name, m in sorted(results[split]["rows"].items(), key=lambda kv: kv[1]["log_loss"]):
            L.append(f"| {name} | {m['n']} | {m['log_loss']:.4f} | {m['brier']:.4f} | {m['rps']:.4f} | {m['accuracy']:.3f} |")
        L.append("")
    L += ["## Test: Log-Loss-Differenz zum Marktdurchschnitt (vor dem Spiel)", "",
          "Positiv = schlechter als der Markt. 95-%-Intervall per Bootstrap über ganze Spielwochen.", "",
          "| Modell | Differenz | 95-%-Intervall |", "|---|---|---|"]
    for name, (d, lo, hi) in sorted(boot.items(), key=lambda kv: kv[1][0]):
        L.append(f"| {name} | {d:+.4f} | [{lo:+.4f}, {hi:+.4f}] |")
    L += ["", "## Test: Log Loss je Saison", "", "| Modell | " + " | ".join(f"{s}/{(s+1)%100:02d}" for s in per_season) + " |",
          "|---|" + "---|" * len(per_season)]
    for name in next(iter(per_season.values())):
        L.append(f"| {name} | " + " | ".join(f"{per_season[s][name]:.4f}" for s in per_season) + " |")
    L += ["", "## Kalibrierung (Test, alle drei Ausgänge gepoolt)", ""]
    for name, t in calib.items():
        L += [f"**{name}**", "", "| Bereich | n | vorhergesagt | beobachtet |", "|---|---|---|---|"]
        for _, r in t.iterrows():
            L.append(f"| {r['bin']} | {r['n']} | {r['vorhergesagt']:.3f} | {r['beobachtet']:.3f} |")
        L.append("")
    L += ["## Parameterwahl (Validierung, Log Loss)", "", f"Elo gewählt: `{elo_best.version}`", ""]
    L += [f"- {p.version}: {ll:.4f}" for ll, p in sorted(elo_grid, key=lambda t: t[0])[:5]]
    L += ["", f"Poisson gewählt: `{poi_best.version}`", ""]
    L += [f"- {p.version}: {ll:.4f}" for ll, p in sorted(poi_grid, key=lambda t: t[0])]
    L += ["", "## Einordnung", "",
          "- Die Marktquoten sind vor dem Spiel, aber zu einem nicht exakt bekannten Zeitpunkt erhoben "
          "(Football-Data: i. d. R. Freitag bzw. Dienstag vor dem Spieltag). Schlussquoten sind nur Referenz.",
          "- Keine Tipico-Quoten in den Daten. Ein besseres Modell bedeutet keinen finanziellen Gewinn."]
    return "\n".join(L) + "\n"


def store_scores(con, match_ids, lam, version, created, rho=None) -> int:
    con.execute("DELETE FROM score_predictions WHERE model_version=? AND match_id IN (%s)"
                % ",".join("?" * len(match_ids)), (version, *match_ids))
    rows = []
    rho = np.zeros(len(match_ids)) if rho is None else np.broadcast_to(rho, (len(match_ids),))
    for mid, (lh, la), r in zip(match_ids, lam, rho):
        if np.isnan(lh):
            continue
        s = models.score_summary(lh, la, rho=float(r))
        rows.append((mid, version, s["lambda_home"], s["lambda_away"], json.dumps(s["top_scores"]), s["p_over25"], created))
    con.executemany("INSERT INTO score_predictions VALUES (?,?,?,?,?,?,?)", rows)
    return len(rows)


def evaluate_scores(hist, lam, mask, rho=None) -> dict:
    """Wie gut sind Tor-Prognosen im Test? Mit einfacher Vergleichsbasis (Ligamittel aus Vorsaisons)."""
    ok = mask & ~np.isnan(lam).any(1)
    hg, ag = hist["hg"].to_numpy(float)[ok], hist["ag"].to_numpy(float)[ok]
    lh, la = lam[ok, 0], lam[ok, 1]
    rr = np.zeros(len(hist)) if rho is None else np.broadcast_to(rho, (len(hist),))
    rr = rr[ok]
    top = np.array([models.score_summary(a, b, top=1, rho=float(r))["top_scores"][0][:2] for a, b, r in zip(lh, la, rr)])
    train = (hist["season"] < 2023).to_numpy() & hist["result"].notna().to_numpy()
    base_h, base_a = hist["hg"][train].mean(), hist["ag"][train].mean()
    common = hist[train].groupby(["hg", "ag"]).size().idxmax()
    over = np.array([models.score_summary(a, b, top=1, rho=float(r))["p_over25"] for a, b, r in zip(lh, la, rr)])
    return {
        "n": int(ok.sum()),
        "exact_score_hit_rate": float(((top[:, 0] == hg) & (top[:, 1] == ag)).mean()),
        "exact_score_hit_rate_baseline": float(((hg == common[0]) & (ag == common[1])).mean()),
        "baseline_score": f"{int(common[0])}:{int(common[1])}",
        "goals_mae": float((np.abs(lh - hg).mean() + np.abs(la - ag).mean()) / 2),
        "goals_mae_baseline": float((np.abs(base_h - hg).mean() + np.abs(base_a - ag).mean()) / 2),
        "over25_brier": float(((over - ((hg + ag) > 2)) ** 2).mean()),
        "over25_observed": float(((hg + ag) > 2).mean()),
        "over25_predicted": float(over.mean()),
    }


def cmd_predict(args) -> None:
    """Prognosen für die laufende Saison mit den auf der Validierung gewählten Parametern."""
    summary = json.loads((REPORTS / "evaluation_summary.json").read_text(encoding="utf-8"))
    ep, pp = models.EloParams(**summary["chosen"]["elo"]), models.PoissonParams(**summary["chosen"]["poisson"])
    con = db.connect(DB_PATH)
    df = load_frame(con)
    rho = float(summary["chosen"].get("rho_next", 0.0))
    elo = models.predict_elo(df, CURRENT, ep)
    poi, lam = models.predict_poisson(df, CURRENT, pp, return_lambdas=True)
    dc = np.full_like(poi, np.nan)
    okl = ~np.isnan(lam).any(1)
    dc[okl] = models.dixon_coles_1x2(lam[okl, 0], lam[okl, 1], rho)
    preds = {ep.version: elo, pp.version: poi, DC_MODEL: dc, APP_MODEL: (elo + dc) / 2}
    cur = (df["season"] == CURRENT).to_numpy()
    created = now_utc()
    n = 0
    for name, p in preds.items():
        ok = cur & ~np.isnan(p).any(1)
        con.executemany("INSERT OR REPLACE INTO predictions VALUES (?,?,?,?,?,?,?)",
                        [(mid, "pre-match", name, *map(float, row), created) for mid, row in zip(df["match_id"][ok], p[ok])])
        n += int(ok.sum())
    cur_ids = df["match_id"][cur]
    store_scores(con, list(cur_ids), lam[cur], pp.version, created, rho)
    con.commit()
    print_preview(df, cur, preds, lam, rho, ep.version)
    today = dt.date.today().isoformat()
    missing = int(((df["season"] == CURRENT) & df["result"].isna() & (df["kickoff_date"] < today)).sum())
    print(f"{n} Prognosen für {sources.season_label(CURRENT)} gespeichert.")
    if missing:
        print(f"WARNUNG: {missing} vergangene Spiele ohne Ergebnis – Daten veraltet. "
              "Die App blendet Prognosen für offene Spiele aus, bis der Import aktualisiert ist.")


def cmd_experiments(args) -> None:
    from . import experiments
    experiments.run()
    print((REPORTS / "experiments_report.md").read_text(encoding="utf-8"))


def print_preview(df, cur, preds, lam, rho, elo_name) -> None:
    """Vorschau der nächsten offenen Spiele im Log (Analyse, keine Tipps)."""
    open_ = np.where(cur & df["result"].isna().to_numpy() & ~np.isnan(lam).any(1))[0]
    if not len(open_):
        return
    first = df.loc[open_[0], "date"]
    nxt = [i for i in open_ if (df.loc[i, "date"] - first) / np.timedelta64(1, "D") <= 4]
    print("\nVorschau nächste Spiele (Modell, keine Wettempfehlung):")
    for i in nxt:
        lh, la = lam[i]
        m = models.score_matrix(lh, la, rho=rho)
        g = np.add.outer(np.arange(m.shape[0]), np.arange(m.shape[1]))
        top = sorted(((m[a, b], a, b) for a in range(6) for b in range(6)), reverse=True)[:8]
        a, e, d = preds[APP_MODEL][i], preds[elo_name][i], preds[DC_MODEL][i]
        print(f"{df.loc[i, 'kickoff_date']} {df.loc[i, 'home']}-{df.loc[i, 'away']}: "
              f"App {a[0]:.3f}/{a[1]:.3f}/{a[2]:.3f} | Elo {e[0]:.3f}/{e[1]:.3f}/{e[2]:.3f} | "
              f"DC {d[0]:.3f}/{d[1]:.3f}/{d[2]:.3f} | xG {lh:.2f}:{la:.2f} rho {rho:+.3f} | "
              f"O1.5 {m[g > 1].sum():.3f} O2.5 {m[g > 2].sum():.3f} O3.5 {m[g > 3].sum():.3f} "
              f"BTTS {m[1:, 1:].sum():.3f} | " + " ".join(f"{a}:{b}={p:.3f}" for p, a, b in top))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="bundesliga_ai")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("import")
    pi.add_argument("--offline", action="store_true", help="nur archivierte Rohdaten verwenden")
    pi.add_argument("--first", type=int, default=FIRST_SEASON)
    sub.add_parser("evaluate")
    sub.add_parser("predict")
    sub.add_parser("experiments", help="Phase-2-Vergleich der Verbesserungsideen")
    args = ap.parse_args(argv)
    {"import": cmd_import, "evaluate": cmd_evaluate, "predict": cmd_predict,
     "experiments": cmd_experiments}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
