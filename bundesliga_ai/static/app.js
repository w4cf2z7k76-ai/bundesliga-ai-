"use strict";
const $app = document.getElementById("app");
const $tip = document.getElementById("tip");
const DEFAULT_MODEL = "elo+dc-mean-v2";
const OUT = [["p_home", "1 · Heimsieg", "s1"], ["p_draw", "X · Remis", "s2"], ["p_away", "2 · Auswärtssieg", "s3"]];

function label(v) {
  if (!v) return "–";
  if (v.startsWith("league-baseline")) return "Liga-Durchschnitt";
  if (v.startsWith("elo+dc")) return "Elo + Dixon-Coles";
  if (v.startsWith("elo+poisson")) return "Elo + Poisson";
  if (v.startsWith("dixon-coles")) return "Dixon-Coles";
  if (v.startsWith("elo-")) return "Elo";
  if (v.startsWith("poisson-")) return "Poisson";
  if (v === "market-avg-prematch") return "Markt Ø vorab";
  if (v === "market-pinnacle-prematch") return "Pinnacle vorab";
  if (v.startsWith("market-avg-closing")) return "Markt Ø Schluss (Ref.)";
  return v;
}
const nameCell = v => `<td><div>${esc(label(v))}</div><div class="small muted ver">${esc(v)}</div></td>`;
// Neutrale Initialen statt Vereinslogos
function initials(name) {
  const skip = /^(fc|sc|sv|vfb|vfl|tsg|bayer|1\.|fsv|rb|borussia|spvgg|dsc|04|05|07|96|98|1846|1899|1910)$/i;
  const words = name.split(/\s+/).filter(w => !skip.test(w));
  const w = words.length ? words : name.split(/\s+/);
  return (w.length > 1 ? w[0][0] + w[1][0] : w[0].slice(0, 3)).toUpperCase();
}
const badge = name => `<span class="badge" aria-hidden="true">${esc(initials(name))}</span>`;
function goalsLine(m) {
  if (m.lambda_home == null) return "";
  const t = m.top_score;
  return `<div class="goals"><span>Erwartete Tore <b>${num(m.lambda_home, 1)} : ${num(m.lambda_away, 1)}</b></span>
    ${t ? `<span>wahrscheinlichstes Ergebnis <b>${t[0]}:${t[1]}</b> · ${pct(t[2])}</span>` : ""}</div>`;
}
function favorite(p) {
  if (!p || p.p_home == null) return "";
  const i = [p.p_home, p.p_draw, p.p_away].indexOf(Math.max(p.p_home, p.p_draw, p.p_away));
  return `<div class="fav">Favorit laut Modell: <b>${OUT[i][1]}</b> · ${pct([p.p_home, p.p_draw, p.p_away][i])}</div>`;
}
const pct = (x, d = 0) => x == null ? "–" : (x * 100).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d }) + " %";
const num = (x, d = 2) => x == null ? "–" : Number(x).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtKick = m => {
  if (m.kickoff_utc) return new Date(m.kickoff_utc).toLocaleString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Berlin" });
  return new Date(m.kickoff_date + "T12:00:00").toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", year: "2-digit" });
};
const fmtUtc = s => s ? new Date(s).toLocaleString("de-DE", { timeZone: "Europe/Berlin" }) : "–";

// Statischer Modus (GitHub Pages): API-Pfade auf vorab exportierte JSON-Dateien abbilden
function staticPath(path) {
  const [p, qs] = path.split("?");
  const q = new URLSearchParams(qs || "");
  if (p === "/api/matches") return `data/matches/${(q.get("season") || "").replace("/", "-")}.json`;
  const m = p.match(/^\/api\/matches\/(.+)\/analysis$/);
  if (m) return `data/analysis/${m[1]}.json`;
  return `data/${p.replace("/api/", "")}.json`;
}

async function api(path) {
  const r = await fetch(window.STATIC_MODE ? staticPath(path) : path, { cache: "no-cache" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || (r.status === 404 ? "Nicht gefunden" : r.statusText));
  return r.json();
}

function stack(p, label) {
  if (!p) return `<span class="lbl">${label}</span><span class="na">nicht verfügbar</span>`;
  const segs = OUT.map(([k, name, cls]) =>
    `<span class="${cls}" style="flex:${p[k]}" data-tip="${esc(label)} · ${name}: ${pct(p[k], 1)}"></span>`).join("");
  return `<span class="lbl">${label}</span><div><div class="stack" role="img" aria-label="${esc(label)}: ${OUT.map(([k, n]) => n + " " + pct(p[k])).join(", ")}">${segs}</div>
    <div class="small muted">${OUT.map(([k]) => pct(p[k])).join(" · ")}</div></div>`;
}
const legend = () => `<div class="legend">${OUT.map(([, n, c]) => `<span><i class="${c}"></i>${n}</span>`).join("")}</div>`;

function staleBanner(f) {
  if (!f || !f.stale) return "";
  return `<div class="banner"><strong>Daten veraltet.</strong> ${f.past_matches_without_result} vergangene Spiele der Saison ${esc(f.season)}
    haben noch kein Ergebnis (letztes Ergebnis: ${esc(f.last_result_date)}). Prognosen für offene Spiele sind ausgeblendet,
    bis der Import aktualisiert ist.</div>`;
}

// ------------------------------------------------------------- Spieltag
async function viewDashboard(q) {
  const [seasons, status] = await Promise.all([api("/api/seasons"), api("/api/status")]);
  const season = q.get("saison") || seasons[0].season;
  const data = await api(`/api/matches?season=${encodeURIComponent(season)}&model=${encodeURIComponent(DEFAULT_MODEL)}`);
  const days = [...new Set(data.matches.map(m => m.matchday).filter(x => x != null))].sort((a, b) => a - b);
  let md = Number(q.get("spieltag"));
  if (!md) {
    const open = data.matches.find(m => m.status === "scheduled" && m.matchday);
    const played = data.matches.filter(m => m.status === "finished" && m.matchday).map(m => m.matchday);
    // Bei veralteten Daten den letzten Spieltag mit Ergebnissen zeigen statt lauter deaktivierter Karten
    md = open && !(season === status.freshness.season && status.freshness.stale) ? open.matchday
       : (played.length ? Math.max(...played) : days[0]);
  }
  const list = data.matches.filter(m => m.matchday === md);
  const fresh = status.freshness;
  const isCurrent = season === fresh.season;
  const hidePred = m => m.status === "scheduled" && isCurrent && fresh.stale;

  $app.innerHTML = `
    <h1>Spieltag ${md ?? "–"} <span class="muted">· ${esc(season)}</span></h1>
    ${isCurrent ? staleBanner(fresh) : ""}
    <div class="controls">
      <select id="season" aria-label="Saison">${seasons.map(s => `<option ${s.season === season ? "selected" : ""}>${esc(s.season)}</option>`).join("")}</select>
      <button id="prev" ${md <= days[0] ? "disabled" : ""}>‹</button>
      <select id="md" aria-label="Spieltag">${days.map(d => `<option value="${d}" ${d === md ? "selected" : ""}>Spieltag ${d}</option>`).join("")}</select>
      <button id="next" ${md >= days[days.length - 1] ? "disabled" : ""}>›</button>
    </div>
    ${legend()}
    <p class="small muted">Modell: Elo + Dixon-Coles (Mittelwert, ${esc(DEFAULT_MODEL)}). Markt: Durchschnittsquote vor dem Spiel, proportional normiert. Keine Tipico-Quoten.</p>
    ${list.map(m => `
      <a class="card match" href="#/spiel/${encodeURIComponent(m.match_id)}">
        <div class="meta"><span>${fmtKick(m)}</span><span>${m.status === "finished" ? "beendet" : "geplant"}</span></div>
        <div class="mrow"><span class="home team"><span>${esc(m.home)}</span>${badge(m.home)}</span>
          <span class="score">${m.status === "finished" ? `${m.home_goals}:${m.away_goals}` : "–:–"}</span>
          <span class="away team">${badge(m.away)}<span>${esc(m.away)}</span></span></div>
        <div class="bars">
          ${hidePred(m) ? `<span class="lbl">Modell</span><span class="na">deaktiviert (Daten veraltet)</span>` : stack(m.p_home != null ? m : null, "Modell")}
          ${stack(m.market, "Markt")}
        </div>
        ${hidePred(m) ? "" : goalsLine(m) + favorite(m)}
      </a>`).join("") || `<p class="muted">Keine Spiele.</p>`}`;
  const go = (s, d) => location.hash = `#/?saison=${encodeURIComponent(s)}${d ? "&spieltag=" + d : ""}`;
  document.getElementById("season").onchange = e => go(e.target.value);
  document.getElementById("md").onchange = e => go(season, e.target.value);
  document.getElementById("prev").onclick = () => go(season, md - 1);
  document.getElementById("next").onclick = () => go(season, md + 1);
}

// ----------------------------------------------------------- Spielanalyse
async function viewMatch(id) {
  const a = await api(`/api/matches/${encodeURIComponent(id)}/analysis`);
  const m = a.match;
  const avg = a.odds.find(o => o.bookmaker === "Market average" && o.observation === "pre-match");
  const main = a.predictions.find(p => p.model_version === DEFAULT_MODEL);
  const formRow = (name, f) => `<div class="card"><b>${esc(name)}</b>
    <div class="form" style="margin:8px 0">${f.last.map(g => `<b title="${esc(g.date)} ${g.venue === "H" ? "vs." : "@"} ${esc(g.opponent)} ${g.score}">${g.res}</b>`).join("") || '<span class="muted small">keine Spiele</span>'}</div>
    <div class="small muted">Letzte ${f.last.length} Spiele (neueste zuerst): ${f.goals_for}:${f.goals_against} Tore. S/U/N = Sieg/Unentschieden/Niederlage.</div></div>`;

  $app.innerHTML = `
    <p><a href="javascript:history.back()" class="small">‹ zurück</a></p>
    <h1>${esc(m.home)} – ${esc(m.away)}</h1>
    <p class="muted">${fmtKick(m)} · ${esc(m.season)}${m.matchday ? ", Spieltag " + m.matchday : ""} ·
      ${m.status === "finished" ? `Ergebnis <b>${m.home_goals}:${m.away_goals}</b>` : "noch nicht gespielt"}</p>
    ${a.warning ? `<div class="banner"><strong>Hinweis.</strong> ${esc(a.warning)}</div>` : ""}

    <h2>Prognoseverteilung</h2>
    <div class="card tablewrap"><table>
      <thead><tr><th>Ausgang</th><th>Quote Ø</th><th>Markt</th><th>Modell</th></tr></thead>
      <tbody>${OUT.map(([k, n], i) => `<tr><td>${n}</td><td>${avg ? num(avg["HDA"[i]]) : "–"}</td>
        <td>${avg?.normalized ? pct(avg.normalized[k], 1) : "–"}</td><td>${main ? pct(main[k], 1) : "–"}</td></tr>`).join("")}</tbody>
    </table>
    <p class="small muted">Quote Ø = Durchschnittsquote vorab, Markt = normiert. Modell = Elo + Dixon-Coles (${esc(DEFAULT_MODEL)}). Normierung entfernt den Overround rechnerisch${avg?.normalized ? ` (hier ${pct(avg.normalized.overround, 1)})` : ""}, liefert aber keine gesicherten wahren Wahrscheinlichkeiten.</p></div>

    ${a.score ? `<h2>Tor-Prognose</h2>
    <div class="card">
      <div class="xg"><div><div class="small muted">${esc(m.home)}</div><div class="xgnum">${num(a.score.lambda_home, 2)}</div></div>
        <div class="small muted">erwartete Tore</div>
        <div><div class="small muted">${esc(m.away)}</div><div class="xgnum">${num(a.score.lambda_away, 2)}</div></div></div>
      <div class="tablewrap"><table><thead><tr><th>Ergebnis</th><th>Wahrscheinlichkeit</th></tr></thead><tbody>
        ${a.score.top_scores.map(([h, g, p]) => `<tr><td>${h}:${g}</td><td>${pct(p, 1)}</td></tr>`).join("")}</tbody></table></div>
      <p class="small muted">Mehr als 2,5 Tore: <b>${pct(a.score.p_over25)}</b>. Aus dem Dixon-Coles-Modell. Auch das wahrscheinlichste
        Ergebnis tritt nur selten genau so ein. Im Test traf es in etwa jedem zehnten Spiel.</p>
    </div>` : ""}

    <h2>Alle Modelle</h2>
    <div class="card tablewrap"><table>
      <thead><tr><th>Modellversion</th><th>1</th><th>X</th><th>2</th></tr></thead>
      <tbody>${a.predictions.map(p => `<tr>${nameCell(p.model_version)}${OUT.map(([k]) => `<td>${pct(p[k], 1)}</td>`).join("")}</tr>`).join("")
        || `<tr><td colspan="4" class="muted">Keine Prognosen gespeichert.</td></tr>`}</tbody></table></div>

    <h2>Quoten (zeitlich gekennzeichnet)</h2>
    <div class="card tablewrap"><table>
      <thead><tr><th>Anbieter</th><th>Zeitpunkt</th><th>1</th><th>X</th><th>2</th><th>Overround</th></tr></thead>
      <tbody>${a.odds.map(o => `<tr><td>${esc(o.bookmaker)}</td><td><span class="pill">${o.observation === "closing" ? "Schluss" : "vorab"}</span></td>
        <td>${num(o.H)}</td><td>${num(o.D)}</td><td>${num(o.A)}</td><td>${o.normalized ? pct(o.normalized.overround, 1) : "–"}</td></tr>`).join("")
        || `<tr><td colspan="6" class="muted">Keine Quoten vorhanden.</td></tr>`}</tbody></table>
    <p class="small muted">Quelle Football-Data. Vorab-Quoten werden laut Quelle meist Freitag bzw. Dienstag vor dem Spieltag erhoben; exakte Uhrzeit unbekannt. Keine Tipico-Daten.</p></div>

    <h2>Form vor dem Spiel</h2>
    <div class="grid2">${formRow(m.home, a.form.home)}${formRow(m.away, a.form.away)}</div>

    <h2>Quellen</h2>
    <div class="card tablewrap"><table>
      <thead><tr><th>Quelle</th><th>Ergebnis</th><th>Anstoß laut Quelle</th><th>Abruf</th></tr></thead>
      <tbody>${a.sources.map(s => `<tr><td>${esc(s.source)}${s.note ? ' <span class="pill">Spiegel</span>' : ""}</td>
        <td>${s.home_goals ?? "–"}:${s.away_goals ?? "–"}</td><td>${esc(s.kickoff_local)}</td><td>${fmtUtc(s.fetched_at)}</td></tr>`).join("")}</tbody></table>
    ${a.issues.length ? `<p class="small">${a.issues.map(i => `${esc(i.severity)}: ${esc(i.kind)} – ${esc(i.detail)}`).join("<br>")}</p>` : ""}</div>`;
}

// ------------------------------------------------------------ Modell-Labor
function calibrationChart(calib) {
  const names = Object.keys(calib);
  const W = 520, H = 360, P = { l: 44, r: 16, t: 14, b: 40 };
  const x = v => P.l + v * (W - P.l - P.r), y = v => H - P.b - v * (H - P.t - P.b);
  const ticks = [0, .2, .4, .6, .8, 1];
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Kalibrierungsdiagramm">`;
  ticks.forEach(t => {
    s += `<line class="axis" x1="${x(0)}" x2="${x(1)}" y1="${y(t)}" y2="${y(t)}"/><text x="${P.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}</text>`;
    s += `<text x="${x(t)}" y="${H - P.b + 16}" text-anchor="middle">${t * 100}</text>`;
  });
  s += `<text x="${(P.l + W - P.r) / 2}" y="${H - 6}" text-anchor="middle">vorhergesagt (%)</text>`;
  s += `<text transform="translate(12 ${(H - P.b + P.t) / 2}) rotate(-90)" text-anchor="middle">beobachtet (%)</text>`;
  s += `<line x1="${x(0)}" y1="${y(0)}" x2="${x(1)}" y2="${y(1)}" stroke="var(--neutral)" stroke-width="1.5" stroke-dasharray="4 4"/>`;
  names.forEach((n, i) => {
    const pts = calib[n].map(r => [x(r.vorhergesagt), y(r.beobachtet), r]);
    s += `<polyline fill="none" stroke="var(--series-${i + 1})" stroke-width="2" points="${pts.map(p => p[0] + "," + p[1]).join(" ")}"/>`;
    pts.forEach(([px, py, r]) => {
      s += `<circle cx="${px}" cy="${py}" r="5" fill="var(--series-${i + 1})" stroke="var(--surface-1)" stroke-width="2"/>`;
      s += `<circle cx="${px}" cy="${py}" r="14" fill="transparent" data-tip="${esc(label(n))} · Bereich ${esc(r.bin)}: vorhergesagt ${pct(r.vorhergesagt, 1)}, beobachtet ${pct(r.beobachtet, 1)} (n = ${r.n})"/>`;
    });
  });
  s += "</svg>";
  const leg = `<div class="legend">${names.map((n, i) => `<span><i style="background:var(--series-${i + 1})"></i>${esc(label(n))}</span>`).join("")}
    <span><i style="background:var(--neutral)"></i>perfekte Kalibrierung</span></div>`;
  return leg + `<div class="chart">${s}</div>`;
}

function metricsTable(rows) {
  const entries = Object.entries(rows).sort((a, b) => a[1].log_loss - b[1].log_loss);
  const sport = entries.filter(([n]) => !n.startsWith("market"));
  const best = Math.min(...sport.map(([, m]) => m.log_loss));
  return `<div class="card tablewrap"><table><thead><tr><th>Modell</th><th class="opt">n</th><th>Log Loss</th><th>Brier</th><th class="opt">RPS</th><th class="opt">Accuracy</th></tr></thead><tbody>
    ${entries.map(([n, m]) => `<tr class="${m.log_loss === best ? "best" : ""}">${nameCell(n)}<td class="opt">${m.n}</td><td>${num(m.log_loss, 4)}</td>
      <td>${num(m.brier, 4)}</td><td class="opt">${num(m.rps, 4)}</td><td class="opt">${pct(m.accuracy, 1)}</td></tr>`).join("")}</tbody></table>
    <p class="small muted">Niedriger ist besser (außer Accuracy). Fett = bestes eigenes Sportmodell. Pinnacle fehlt für einen Teil von 2025/26 (n kleiner).</p></div>`;
}

async function viewLabor() {
  const e = await api("/api/evaluation");
  const boot = Object.entries(e.bootstrap_vs_market_test).sort((a, b) => a[1][0] - b[1][0]);
  const seasons = Object.keys(e.per_season_test_log_loss || {});
  const models = seasons.length ? Object.keys(e.per_season_test_log_loss[seasons[0]]) : [];
  $app.innerHTML = `
    <h1>Modell-Labor</h1>
    <p class="muted">Walk-forward, keine zufällige Aufteilung. Training 2016/17–2018/19, Validierung 2019/20–2022/23,
      gesperrter Test 2023/24–2025/26. Auswertung vom ${fmtUtc(e.created)}, Datenstand <code>${esc(e.data_version)}</code>.</p>
    <h2>Test (${e.splits.test.n} Spiele)</h2>${metricsTable(e.splits.test.rows)}
    <h2>Abstand zum Markt (Test, Log Loss)</h2>
    <div class="card tablewrap"><table><thead><tr><th>Modell</th><th>Diff.</th><th>95-%-Intervall</th></tr></thead><tbody>
      ${boot.map(([n, [d, lo, hi]]) => `<tr>${nameCell(n)}<td>${d > 0 ? "+" : ""}${num(d, 3)}</td><td>${num(lo, 3)} bis ${num(hi, 3)}</td></tr>`).join("")}
    </tbody></table><p class="small muted">Positiv = schlechter als die normierte Durchschnittsquote. Intervall per Bootstrap über ganze Spielwochen.</p></div>
    <h2>Kalibrierung (Test)</h2>
    <div class="card">${calibrationChart(e.calibration)}
      <p class="small muted">Alle drei Ausgänge gepoolt. Punkte nahe der gestrichelten Linie = gut kalibriert. Tippen/Hovern zeigt Werte.</p></div>
    <h2>Log Loss je Testsaison</h2>
    <div class="card tablewrap"><table><thead><tr><th>Modell</th>${seasons.map(s => `<th>${s}/${String((+s + 1) % 100).padStart(2, "0")}</th>`).join("")}</tr></thead><tbody>
      ${models.map(n => `<tr>${nameCell(n)}${seasons.map(s => `<td>${num(e.per_season_test_log_loss[s][n], 4)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    ${e.score_test ? `<h2>Tor-Prognose im Test</h2>
    <div class="card tablewrap"><table><thead><tr><th>Kennzahl</th><th>Dixon-Coles</th><th>Vergleich</th></tr></thead><tbody>
      <tr><td>Exaktes Ergebnis getroffen</td><td>${pct(e.score_test.exact_score_hit_rate, 1)}</td><td>${pct(e.score_test.exact_score_hit_rate_baseline, 1)} (immer ${esc(e.score_test.baseline_score)})</td></tr>
      <tr><td>Abweichung Tore je Team</td><td>${num(e.score_test.goals_mae, 2)}</td><td>${num(e.score_test.goals_mae_baseline, 2)} (Ligamittel)</td></tr>
      <tr><td>Über 2,5 Tore (vorhergesagt / echt)</td><td>${pct(e.score_test.over25_predicted, 1)}</td><td>${pct(e.score_test.over25_observed, 1)}</td></tr>
    </tbody></table><p class="small muted">Exakte Ergebnisse sind kaum vorhersagbar. Die erwarteten Tore liegen näher an der Wirklichkeit als der Ligadurchschnitt.</p></div>` : ""}
    ${e.experiments ? `<h2>Verbesserungsversuche</h2>
    <div class="card tablewrap"><table><thead><tr><th>Idee</th><th>Ergebnis</th><th>Δ Test</th><th class="opt">Val</th><th class="opt">Test</th></tr></thead><tbody>
      ${e.experiments.rows.filter(r => r.baseline).map(r => `<tr class="${r.verdict === "besser" ? "best" : ""}"><td><div>${esc(r.name)}</div>
        <div class="small muted">vs. ${esc(r.baseline)}</div></td><td>${r.verdict === "besser" ? "✓ besser" : "✗ kein Gewinn"}</td>
        <td>${r.d_test[0] > 0 ? "+" : ""}${num(r.d_test[0], 4)}<div class="small muted">${num(r.d_test[1], 3)} bis ${num(r.d_test[2], 3)}</div></td>
        <td class="opt">${num(r.val, 4)}</td><td class="opt">${num(r.test, 4)}</td></tr>`).join("")}</tbody></table>
      <p class="small muted">Log Loss, kleiner ist besser. Δ negativ = besser als das Gegenstück. Übernommen wird nur, was auf der
        Validierung (mind. 0,0005) und im gesperrten Test besser ist. Gemeinsame Spiele: Validierung ${e.experiments.n.validation}, Test ${e.experiments.n.test}.</p></div>` : ""}
    <h2>Validierung (${e.splits.validation.n} Spiele)</h2>${metricsTable(e.splits.validation.rows)}
    <p class="small muted">Gewählte Parameter: ${esc(e.chosen?.elo_version)}, ${esc(e.chosen?.poisson_version)}, Dixon-Coles ρ = ${num(e.chosen?.rho_next, 3)}. Ein komplexeres Modell wird nur übernommen,
      wenn es im unabhängigen Test robust besser ist.</p>`;
}

// ------------------------------------------------------------ Systemstatus
async function viewStatus() {
  const s = await api("/api/status");
  const f = s.freshness;
  $app.innerHTML = `
    <h1>Systemstatus</h1>
    ${f.stale ? staleBanner(f) : `<div class="card">Daten aktuell: letztes Ergebnis ${esc(f.last_result_date)}.</div>`}
    ${s.exported_at ? `<div class="card small">Letzte automatische Aktualisierung: <b>${fmtUtc(s.exported_at)}</b></div>` : ""}
    <div class="card small">Datenbank: ${s.counts.matches} Spiele, ${s.counts.odds} Quoten, ${s.counts.predictions} Prognosen ·
      ${(s.database.size_bytes / 1e6).toFixed(1)} MB · geändert ${fmtUtc(s.database.modified_utc)}</div>
    <h2>Datenprobleme</h2>
    <div class="card tablewrap"><table><thead><tr><th>Art</th><th>Schwere</th><th>Anzahl</th></tr></thead><tbody>
      ${s.issues.map(i => `<tr><td>${esc(i.kind)}</td><td>${esc(i.severity)}</td><td>${i.n}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">Keine.</td></tr>`}
    </tbody></table>${s.issue_details.slice(0, 10).map(i => `<p class="small muted">${esc(i.severity)} · ${esc(i.kind)} ${esc(i.match_id || "")}: ${esc(i.detail.split("\n")[0])}</p>`).join("")}</div>
    <h2>Quellen</h2>
    <div class="card tablewrap"><table><thead><tr><th>Quelle</th><th>Abruf</th><th>SHA-256</th><th>Weg</th></tr></thead><tbody>
      ${s.sources.map(x => `<tr><td title="${esc(x.url)}">${esc(x.source)} · ${esc(x.url.split("/").slice(-2).join("/"))}</td><td>${fmtUtc(x.fetched_at)}</td>
        <td><code>${esc(x.sha256.slice(0, 12))}</code></td><td>${x.note ? '<span class="pill">Spiegel</span>' : "direkt"}</td></tr>`).join("")}
    </tbody></table></div>`;
}

// ------------------------------------------------------------ Design-Wahl
const THEME_BAR = { klar: "#ffffff", stadion: "#0f2a1c", neon: "#0a0d1f" };
function setDesign(d) {
  document.documentElement.dataset.design = d;
  localStorage.setItem("design", d);
  document.querySelectorAll("[data-design-pick]").forEach(b => b.classList.toggle("on", b.dataset.designPick === d));
  document.querySelector('meta[name="theme-color"]').content = THEME_BAR[d] || "#191919";
}
document.querySelectorAll("[data-design-pick]").forEach(b => b.onclick = () => setDesign(b.dataset.designPick));
setDesign(document.documentElement.dataset.design);

// ------------------------------------------------------------------ Router
async function route() {
  const [path, qs] = (location.hash.slice(1) || "/").split("?");
  const q = new URLSearchParams(qs || "");
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("active",
    (a.dataset.nav === "labor" && path === "/labor") || (a.dataset.nav === "status" && path === "/status") ||
    (a.dataset.nav === "dashboard" && (path === "/" || path.startsWith("/spiel")))));
  try {
    if (path.startsWith("/spiel/")) await viewMatch(decodeURIComponent(path.slice(7)));
    else if (path === "/labor") await viewLabor();
    else if (path === "/status") await viewStatus();
    else await viewDashboard(q);
  } catch (err) {
    $app.innerHTML = `<div class="banner bad"><strong>Fehler.</strong> ${esc(err.message)}</div>`;
  }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
route();

// Tooltip (Maus und Touch)
function showTip(e) {
  const t = e.target.closest("[data-tip]");
  if (!t) { $tip.hidden = true; return; }
  $tip.textContent = t.dataset.tip;
  $tip.hidden = false;
  const x = (e.touches ? e.touches[0].clientX : e.clientX), y = (e.touches ? e.touches[0].clientY : e.clientY);
  $tip.style.left = Math.min(x + 12, innerWidth - $tip.offsetWidth - 8) + "px";
  $tip.style.top = (y - $tip.offsetHeight - 12) + "px";
}
document.addEventListener("mousemove", showTip);
document.addEventListener("touchstart", showTip, { passive: true });
