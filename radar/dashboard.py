"""Tableaux de bord de la copie de paris : deux pages HTML autonomes (simulation, réel), réécrites toutes les 15 s.

Ouvrir : open "$HOME/Library/Application Support/polymarket-radar/tableau-simulation.html" (ou tableau-reel.html).
Les données sont incluses dans la page ; les textes venant de Polymarket sont insérés en textContent, jamais en HTML.
"""
from __future__ import annotations

import json
import re
import statistics

FILES = {"sim": "tableau-simulation.html", "live": "tableau-reel.html"}


def _book_stats(book: dict, prices: dict) -> dict:
    closed, opn = book["closed"], book["open"]
    staked = sum(c["cost"] for c in closed)
    value = sum(p["shares"] * prices.get(p["token"], 0.0) for p in opn.values() if p["token"] in prices)
    priced = all(p["token"] in prices for p in opn.values())
    return {"closed": len(closed), "wins": sum(1 for c in closed if c["pnl"] > 0), "pnl": sum(c["pnl"] for c in closed),
            "staked": staked, "open": len(opn), "open_cost": sum(p["cost"] for p in opn.values()),
            "open_value": value if priced else None, "pending": sum(1 for p in opn.values() if p.get("sell_floor"))}


def _curve(book: dict) -> list:
    pts, cum = [], 0.0
    for c in sorted(book["closed"], key=lambda c: c.get("closed_ts", 0)):
        cum += c["pnl"]
        pts.append([c.get("closed_ts", 0), round(cum, 4), round(c["pnl"], 4), c.get("title", "")])
    return pts


def _log_for(lines: list[str], book: str) -> list[str]:
    """Journal d'une page : ses propres lignes et les lignes communes (ordres ignorés, erreurs)."""
    other = "réel" if book == "sim" else "sim"
    return [ln for ln in lines if not re.match(rf"^\S+ \S+ {other}\b", ln)]


def build(st: dict, now: int, book: str, live: bool, stopped: bool, prices: dict, settings: dict,
          spent_today: float, ui_token: str = "", scouting: dict | None = None, odds: dict | None = None) -> dict:
    b = st["books"][book]
    hidden = {"closed": 0, "open": 0, "pnl": 0.0, "names": []}
    if book == "sim":  # simulation : seulement les comptes suivis aujourd'hui (le réel montre tout, c'est de l'argent)
        keep = settings["leaders"]
        gone = [c for c in b["closed"] if c["wallet"] not in keep]
        gone_open = [p for p in b["open"].values() if p["wallet"] not in keep]
        hidden = {"closed": len(gone), "open": len(gone_open), "pnl": sum(c["pnl"] for c in gone),
                  "names": sorted({c["leader"] for c in gone} | {p["leader"] for p in gone_open})}
        b = {**b, "closed": [c for c in b["closed"] if c["wallet"] in keep],
             "open": {k: p for k, p in b["open"].items() if p["wallet"] in keep}}
    stats = st["stats"]
    lags = stats.get("lags", []) if book == "sim" else stats.get("live_lags", [])
    skips = dict(stats.get("skips", {}))
    if book == "live":
        for k, v in stats.get("live_skips", {}).items():
            skips[k] = skips.get(k, 0) + v
    scouting = scouting or {}
    cards = scouting.get("followed", {})
    leaders = []
    for wallet, name in settings["leaders"].items():
        closed = [c for c in b["closed"] if c["wallet"] == wallet]
        mine = [lag for _, who, lag in lags if who == name]
        leaders.append({"name": name, "wallet": wallet, "copies": len(mine), "closed": len(closed),
                        "wins": sum(1 for c in closed if c["pnl"] > 0), "pnl": sum(c["pnl"] for c in closed),
                        "open": sum(1 for p in b["open"].values() if p["wallet"] == wallet),
                        "lag": statistics.median(mine) if mine else None, "card": cards.get(wallet)})
    opened = [{"leader": p["leader"], "title": p["title"], "slug": p["event_slug"], "outcome": p["outcome"],
               "cost": p["cost"], "shares": p["shares"], "paid": p["cost"] / p["shares"] if p["shares"] else 0,
               "leader_price": p.get("leader_price"), "bid": prices.get(p["token"]), "odds": (odds or {}).get(p["token"]), "buys": p.get("buys", 1),
               "ts": p.get("ts", 0), "sell_floor": p.get("sell_floor")}
              for p in sorted(b["open"].values(), key=lambda p: -p.get("ts", 0))]
    closed = sorted(({"leader": c["leader"], "title": c["title"], "slug": c["event_slug"], "outcome": c["outcome"],
                      "cost": c["cost"], "proceeds": c.get("proceeds", 0), "pnl": c["pnl"], "how": c.get("how", ""),
                      "ts": c.get("closed_ts", 0)} for c in b["closed"]), key=lambda r: -r["ts"])[:50]
    return {"book": book, "files": FILES, "ui_token": ui_token, "now": now, "live": live, "stopped": stopped, "spent_today": spent_today,
            "settings": settings, "stats": _book_stats(b, prices), "curve": _curve(b),
            "lag": statistics.median([lag for *_, lag in lags]) if lags else None, "copies": len(lags),
            "skips": skips, "leaders": leaders, "open": opened, "closed": closed, "hidden": hidden,
            "scout": {"ts": scouting.get("ts"), "days": scouting.get("days", 30), "scanned": scouting.get("scanned", 0),
                      "rules": scouting.get("rules", {}),
                      "candidates": [c for c in scouting.get("candidates", []) if c["wallet"] not in settings["leaders"]]},
            "log": _log_for(st["log"], book)[-40:][::-1]}


def render(st: dict, now: int, book: str = "sim", live: bool = False, stopped: bool = False,
           prices: dict | None = None, settings: dict | None = None, spent_today: float = 0.0, ui_token: str = "",
           scouting: dict | None = None, odds: dict | None = None) -> str:
    data = build(st, now, book, live, stopped, prices or {}, settings or {"leaders": {}}, spent_today, ui_token, scouting, odds)
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("/*DATA*/null", blob)


PAGE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="15">
<title>Copie de paris</title>
<style>
.viz-root {
  color-scheme: light;
  --plane: #f9f9f9; --surface-1: #ffffff; --text-primary: #191919; --text-secondary: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
  --series-1: #257de0; --series-2: #f47230;
  --up: #006c10; --down: #c62f30; --good: #0aac23; --warning: #fbb315; --critical: #dc3c3d;
  --meter-track: #cce3fd;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --plane: #0b0b0b; --surface-1: #191919; --text-primary: #efefef; --text-secondary: #9c9c9c;
    --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
    --series-1: #338ced; --series-2: #e76624; --up: #53c556; --down: #eb6263; --meter-track: #0e3d7e;
  }
}
* { box-sizing: border-box; }
body { margin: 0; }
.viz-root { background: var(--plane); color: var(--text-primary); min-height: 100vh;
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; padding: 24px; }
.wrap { max-width: 1100px; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
header { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 16px; }
h1 { font-size: 20px; margin: 0; font-weight: 650; }
h2 { font-size: 15px; margin: 0 0 12px; font-weight: 600; }
.muted { color: var(--text-secondary); }
.pill { display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px; border-radius: 999px;
  border: 1px solid var(--border); background: var(--surface-1); font-weight: 600; font-size: 13px; }
.dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.banner { padding: 10px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--surface-1);
  border-left: 4px solid var(--warning); }
.card { background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 16px; min-width: 0; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; }
.kpi .label { color: var(--text-secondary); font-size: 13px; }
.kpi .value { font-size: 28px; font-weight: 650; margin-top: 2px; }
.kpi .sub { color: var(--text-secondary); font-size: 13px; margin-top: 2px; }
.up { color: var(--up); } .down { color: var(--down); }
.meter { height: 8px; border-radius: 4px; background: var(--meter-track); margin-top: 8px; overflow: hidden; }
.meter > i { display: block; height: 100%; background: var(--series-1); border-radius: 4px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { text-align: left; color: var(--text-secondary); font-weight: 500; padding: 6px 8px; border-bottom: 1px solid var(--axis); white-space: nowrap; }
td { padding: 6px 8px; border-bottom: 1px solid var(--grid); vertical-align: top; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
a { color: inherit; text-decoration-color: var(--axis); text-underline-offset: 2px; }
.scroll { overflow-x: auto; }
.control { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
.control-act { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.btn { font: inherit; font-weight: 600; padding: 8px 16px; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--border); background: var(--surface-1); color: var(--text-primary); }
.btn.go { background: var(--series-2); border-color: var(--series-2); color: #ffffff; }
.btn:disabled { opacity: .5; cursor: default; }
.chart { position: relative; }
.chart svg { display: block; max-width: 100%; }
.tip { position: absolute; pointer-events: none; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 8px; padding: 6px 10px; font-size: 12px; box-shadow: 0 4px 14px rgba(0,0,0,.12); display: none; max-width: 340px; }
.legend { display: flex; gap: 16px; font-size: 13px; color: var(--text-secondary); margin-bottom: 8px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend i { width: 14px; height: 2px; display: inline-block; }
.empty { color: var(--text-secondary); padding: 24px 0; text-align: center; }
details summary { cursor: pointer; color: var(--text-secondary); font-size: 13px; margin-top: 10px; }
.log { font: 12px/1.5 ui-monospace, SFMono-Regular, Menlo, monospace; color: var(--text-secondary); max-height: 320px; overflow: auto; }
.grid2 { display: grid; grid-template-columns: 2fr 1fr; gap: 16px; }
@media (max-width: 820px) { .grid2 { grid-template-columns: 1fr; } .viz-root { padding: 12px; } }
</style>
</head>
<body>
<div class="viz-root"><div class="wrap" id="app"></div></div>
<script>
const D = /*DATA*/null;
const app = document.getElementById("app");
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v; else if (k === "style") n.style.cssText = v; else n.setAttribute(k, v);
  }
  for (const k of kids) if (k !== null && k !== undefined) n.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return n;
};
const usd = (v, sign = false) => (sign && v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2).replace(".", ",") + " $";
const pct = v => v == null ? "—" : Math.round(v * 100) + " %";
const cents = v => v == null ? "—" : (v * 100).toFixed(1).replace(".", ",") + "¢";
const tone = v => v > 0.005 ? "up" : v < -0.005 ? "down" : "";
const when = ts => new Date(ts * 1000).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const link = (slug, title) => { const a = el("a", { target: "_blank", rel: "noopener" }, title);
  a.href = "https://polymarket.com/event/" + encodeURIComponent(slug); return a; };

// ---- en-tête et état du bot
const SIM = D.book === "sim", COLOR = SIM ? "var(--series-1)" : "var(--series-2)";
const age = Math.max(0, Math.round(Date.now() / 1000 - D.now));
const state = D.stopped ? ["En pause (fichier STOP)", "var(--warning)"]
  : SIM ? ["Simulation · sans argent", "var(--series-1)"]
  : D.live ? ["Réel activé", "var(--series-2)"] : ["Réel coupé", "var(--text-secondary)"];
document.title = (SIM ? "Simulation" : "Réel") + " · copie de paris";
const other = el("a", { href: location.protocol === "http:" ? (SIM ? "/reel" : "/") : (SIM ? D.files.live : D.files.sim) }, SIM ? "Voir le réel →" : "Voir la simulation →");
app.append(el("header", {},
  el("h1", {}, SIM ? "Copie de paris · Simulation" : "Copie de paris · Réel"),
  el("span", { class: "pill" }, el("i", { class: "dot", style: "background:" + state[1] }), state[0]),
  el("span", { class: "muted" }, D.offline ? "Photo du " + when(D.now) + " · retape /tableau sur Telegram pour rafraîchir"
     : "Mis à jour " + (age < 60 ? "il y a " + age + " s" : "le " + when(D.now)) +
     " · un regard toutes les " + D.settings.poll + " s · page rechargée toutes les 15 s"),
  D.offline ? "" : el("span", { style: "margin-left:auto" }, other)));
if (age > 90 && !D.offline) app.append(el("div", { class: "banner" },
  "⚠ Le bot ne s'est pas mis à jour depuis " + Math.round(age / 60) + " min : Mac en veille, éteint, ou service arrêté."));
if (SIM && D.hidden && (D.hidden.closed || D.hidden.open)) app.append(el("div", { class: "banner", style: "border-left-color:var(--axis)" },
  "Chiffres limités aux comptes suivis aujourd'hui. Masqués (comptes retirés : " + D.hidden.names.join(", ") + ") : " +
  D.hidden.closed + " paris terminés (" + usd(D.hidden.pnl, true) + ")" + (D.hidden.open ? ", " + D.hidden.open + " en cours" : "") + "."));
if (!SIM && !D.live && !D.stats.closed && !D.stats.open) app.append(el("div", { class: "banner", style: "border-left-color:var(--axis)" },
  "Le mode réel est coupé : cette page se remplira quand tu l'activeras. En attendant, suis la simulation. " +
  "Une fois activé : " + D.settings.stake + " $ par mise, " + D.settings.max_day + " $ par jour au maximum."));

// ---- bouton marche / arrêt (page Réel, servie par le bot sur http://127.0.0.1:8790)
if (!SIM && !D.offline) {  // pas de bouton dans la photo envoyée par /tableau
  const served = location.protocol === "http:" && D.ui_token;
  const msg = el("div", { class: "muted", style: "font-size:13px" });
  const btn = el("button", { class: "btn" + (D.live ? "" : " go"), type: "button" }, D.live ? "Couper le réel" : "Lancer le réel");
  const card = el("div", { class: "card control" },
    el("div", {}, el("h2", { style: "margin:0 0 4px" }, D.live ? "Le réel est activé" : "Le réel est coupé"),
      el("div", { class: "muted", style: "font-size:13px" }, D.live
        ? "Chaque nouvel ordre des 3 comptes est copié avec " + D.settings.stake + " $ (au plus " + D.settings.max_day + " $ par jour). Couper n'annule pas les paris déjà pris."
        : "Le lancer copie leurs prochains ordres avec de l'argent réel : " + D.settings.stake + " $ par mise, " + D.settings.max_day + " $ par jour au maximum. VPN allumé et Mac réveillé.")),
    served ? el("div", { class: "control-act" }, btn, msg)
           : el("div", { class: "muted", style: "font-size:13px" }, "Pour avoir le bouton, ouvre cette page via le bot : ",
               el("a", { href: "http://127.0.0.1:8790/reel" }, "http://127.0.0.1:8790/reel")));
  btn.addEventListener("click", async () => {
    const on = !D.live;
    if (on && prompt("Copie en RÉEL : " + D.settings.stake + " $ par mise, " + D.settings.max_day + " $ par jour au maximum.\nTape OUI pour lancer.") !== "OUI") {
      msg.textContent = "Annulé, rien n'a changé."; return; }
    if (!on && !confirm("Couper le réel ? La simulation continue, les paris déjà pris restent ouverts.")) return;
    btn.disabled = true; msg.textContent = on ? "Lancement…" : "Arrêt…";
    try {
      const r = await fetch("/api/live", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ on, confirm: on ? "OUI" : "", token: D.ui_token }) });
      const j = await r.json();
      if (!j.ok) { msg.textContent = "⚠ " + (j.error || "refusé"); btn.disabled = false; return; }
      msg.textContent = on ? "Réel activé. Le bot redémarre pour lire ta clé (~15 s), la page va se recharger." : "Réel coupé.";
      setTimeout(() => location.reload(), on ? 20000 : 3000);
    } catch (e) {
      msg.textContent = "Le bot redémarre, la page va se recharger."; setTimeout(() => location.reload(), 15000);
    }
  });
  app.append(card);
  if (served) {  // mise à jour depuis GitHub : le serveur s'il y en a un, sinon ce Mac (tests d'abord)
    const umsg = el("span", { class: "muted", style: "font-size:13px" });
    const ubtn = el("button", { class: "btn", type: "button" }, "Mettre le bot à jour");
    ubtn.addEventListener("click", async () => {
      if (!confirm("Mettre le bot à jour depuis GitHub ?\nTests d'abord, puis redémarrage (1 à 2 min). Le réel reste allumé ou coupé comme maintenant.")) return;
      ubtn.disabled = true; umsg.textContent = "Mise à jour en cours (téléchargement, tests, redémarrage)…";
      try {
        const r = await fetch("/api/update", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: D.ui_token }) });
        const j = await r.json();
        if (!j.ok) { umsg.textContent = "⚠ " + (j.error || "refusée"); ubtn.disabled = false; return; }
        umsg.textContent = j.started ? "Lancée : la page se rechargera dans 1 min." : "✅ À jour : " + (j.version || "") + ". Rechargement…";
        setTimeout(() => location.reload(), j.started ? 60000 : 20000);
      } catch (e) { umsg.textContent = "Le bot redémarre, la page va se recharger."; setTimeout(() => location.reload(), 30000); }
    });
    app.append(el("div", { class: "control-act", style: "justify-content:flex-end" }, umsg, ubtn));
  }
}

// ---- indicateurs
const S = D.stats;
const kpi = (label, value, sub, cls = "", extra = null) =>
  el("div", { class: "card kpi" }, el("div", { class: "label" }, label), el("div", { class: "value " + cls }, value),
     sub ? el("div", { class: "sub" }, sub) : null, extra);
const roi = S.staked ? (S.pnl >= 0 ? "+" : "−") + Math.abs(Math.round(S.pnl / S.staked * 100)) + " % des mises · " : "";
const kpis = el("div", { class: "kpis" },
  kpi("Résultat", usd(S.pnl, true), S.closed ? roi + S.closed + " paris terminés" : "aucun pari terminé", tone(S.pnl)),
  kpi("Taux de réussite", S.closed ? pct(S.wins / S.closed) : "—", S.closed ? S.wins + " gagnants sur " + S.closed : "en attente des premiers résultats"),
  kpi("En cours", String(S.open), usd(S.open_cost) + " engagés" + (S.open_value == null ? "" : " · valeur de revente " + usd(S.open_value)) +
      (S.pending ? " · " + S.pending + " ventes en attente" : "")),
  kpi("Délai de copie", D.lag == null ? "—" : Math.round(D.lag) + " s", D.copies ? "médiane sur " + D.copies + " copies, après leur ordre" : "pas encore de copie"));
if (!SIM) {
  const share = Math.min(1, D.spent_today / D.settings.max_day);
  kpis.append(kpi("Mises du jour", usd(D.spent_today), "sur " + D.settings.max_day + " $ max · " + D.settings.stake + " $ par mise", "",
    el("div", { class: "meter", title: "Mises du jour" }, el("i", { style: "width:" + (share * 100) + "%" }))));
}
app.append(kpis);

// ---- courbe du résultat cumulé (marches : il ne change qu'à la fin d'un pari), dessinée à la taille réelle
function chart(pts) {
  const card = el("div", { class: "card" }, el("h2", {}, "Résultat cumulé des paris terminés"));
  if (!pts.length) { card.append(el("div", { class: "empty" }, "Pas encore de pari terminé : la courbe apparaîtra au premier résultat.")); return card; }
  const H = 220, m = { l: 58, r: 70, t: 14, b: 26 };
  const NS = "http://www.w3.org/2000/svg", s = (tag, a) => { const n = document.createElementNS(NS, tag); for (const k in a) n.setAttribute(k, a[k]); return n; };
  const box = el("div", { class: "chart" }), tip = el("div", { class: "tip" });
  const first = pts[0][0], x1 = Math.max(D.now, pts[pts.length - 1][0]);
  const x0 = first - Math.max(600, (x1 - first) * 0.04);  // un peu d'air avant le premier pari
  const vals = pts.map(p => p[1]).concat([0]);
  const lo = Math.min(...vals), hi = Math.max(...vals), span = Math.max(hi - lo, 0.1);
  const stepY = [0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find(v => span / v <= 4) || 2000;
  const y0 = Math.floor(lo / stepY - 1e-9) * stepY, y1 = Math.max(Math.ceil(hi / stepY + 1e-9) * stepY, y0 + stepY);
  const dec = stepY < 1 ? 2 : 0;
  const fmt = v => (v > 1e-9 ? "+" : v < -1e-9 ? "−" : "") + Math.abs(v).toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec }) + " $";
  const short = x1 - x0 < 3 * 86400;
  const draw = () => {
    const W = Math.max(320, box.clientWidth || 760);
    const X = t => m.l + (t - x0) / (x1 - x0) * (W - m.l - m.r), Y = v => m.t + (y1 - v) / (y1 - y0) * (H - m.t - m.b);
    const svg = s("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Résultat cumulé en dollars au fil du temps" });
    for (let v = y0; v <= y1 + 1e-9; v += stepY) {
      const zero = Math.abs(v) < 1e-9;
      svg.append(s("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: zero ? "var(--axis)" : "var(--grid)", "stroke-width": 1 }));
      const t = s("text", { x: m.l - 8, y: Y(v) + 4, "text-anchor": "end", "font-size": 11, fill: "var(--text-secondary)" });
      t.textContent = fmt(v); svg.append(t);
    }
    const ticks = Math.max(2, Math.min(5, Math.floor((W - m.l - m.r) / 140)));
    for (let i = 0; i <= ticks; i++) {
      const t0 = x0 + (x1 - x0) * i / ticks, t = s("text", { x: X(t0), y: H - 6, "text-anchor": i === 0 ? "start" : i === ticks ? "end" : "middle", "font-size": 11, fill: "var(--text-secondary)" });
      t.textContent = new Date(t0 * 1000).toLocaleString("fr-FR", short ? { hour: "2-digit", minute: "2-digit" } : { day: "2-digit", month: "2-digit" });
      svg.append(t);
    }
    let d = `M${X(x0)},${Y(0)}`;
    for (const [t, v] of pts) d += `H${X(t)}V${Y(v)}`;
    d += `H${X(x1)}`;
    svg.append(s("path", { d: d + `V${Y(0)}Z`, fill: COLOR, "fill-opacity": 0.10, stroke: "none" }));
    svg.append(s("path", { d, fill: "none", stroke: COLOR, "stroke-width": 2, "stroke-linejoin": "round" }));
    for (const [t, v, pnl] of pts)
      svg.append(s("circle", { cx: X(t), cy: Y(v), r: 4, fill: pnl > 0 ? "var(--up)" : pnl < 0 ? "var(--down)" : "var(--axis)", stroke: "var(--surface-1)", "stroke-width": 2 }));
    const last = pts[pts.length - 1][1];
    const lb = s("text", { x: X(x1) + 8, y: Y(last) + 4, "font-size": 12, "font-weight": 600, fill: "var(--text-primary)" });
    lb.textContent = usd(last, true); svg.append(lb);
    const cross = s("line", { y1: m.t, y2: H - m.b, stroke: "var(--axis)", "stroke-width": 1, visibility: "hidden" }); svg.append(cross);
    const hit = s("rect", { x: m.l, y: 0, width: W - m.l - m.r, height: H, fill: "transparent" }); svg.append(hit);
    hit.addEventListener("pointermove", e => {
      const px = e.clientX - svg.getBoundingClientRect().left;
      const p = pts.reduce((b, c) => Math.abs(X(c[0]) - px) < Math.abs(X(b[0]) - px) ? c : b, pts[0]);
      cross.setAttribute("x1", X(p[0])); cross.setAttribute("x2", X(p[0])); cross.setAttribute("visibility", "visible");
      tip.replaceChildren(el("div", { class: "muted" }, when(p[0])), p[3] ? el("div", {}, p[3]) : "",
        el("div", {}, "Ce pari : ", el("b", { class: tone(p[2]) }, usd(p[2], true)), " · cumul : ", el("b", {}, usd(p[1], true))));
      tip.style.display = "block";
      tip.style.left = Math.max(0, Math.min(X(p[0]) + 12, W - tip.offsetWidth)) + "px"; tip.style.top = "8px";
    });
    hit.addEventListener("pointerleave", () => { tip.style.display = "none"; cross.setAttribute("visibility", "hidden"); });
    box.replaceChildren(svg, tip);
  };
  let lastW = 0;
  new ResizeObserver(() => { if (box.clientWidth && box.clientWidth !== lastW) { lastW = box.clientWidth; draw(); } }).observe(box);
  card.append(box);
  card.append(el("details", {}, el("summary", {}, "Voir les valeurs"),
    el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, "Date"), el("th", {}, "Pari"), el("th", { class: "num" }, "Résultat"), el("th", { class: "num" }, "Cumul"))),
      el("tbody", {}, ...pts.map(([t, v, pnl, title]) => el("tr", {}, el("td", {}, when(t)), el("td", {}, title || "—"),
        el("td", { class: "num " + tone(pnl) }, usd(pnl, true)), el("td", { class: "num" }, usd(v, true)))))))));
  return card;
}

// ---- par compte copié (case cochée = copié) + comptes au même profil à ajouter
const followEditable = location.protocol === "http:" && D.ui_token;
const money = v => (v < 0 ? "−" : "") + Math.round(Math.abs(v)).toLocaleString("fr-FR") + " $";
const ago = ts => { if (!ts) return "—"; const h = (D.now - ts) / 3600;
  return h < 1 ? "il y a " + Math.max(1, Math.round(h * 60)) + " min" : h < 48 ? "il y a " + Math.round(h) + " h" : "il y a " + Math.round(h / 24) + " j"; };
const profile = (wallet, name) => { const a = el("a", { target: "_blank", rel: "noopener" }, name);
  a.href = "https://polymarket.com/profile/" + encodeURIComponent(wallet); return a; };
const followMsg = el("div", { class: "muted", style: "font-size:12px;margin-top:8px" });
const toggle = (wallet, on) => {
  const box = el("input", { type: "checkbox", "aria-label": on ? "Arrêter de copier ce compte" : "Copier ce compte" });
  box.checked = on; box.disabled = !followEditable;
  box.addEventListener("change", async () => {
    const add = box.checked;
    if (!confirm(add ? "Copier ce compte (simulation et réel, mêmes règles) ?" : "Arrêter de copier ce compte ? Les paris déjà pris restent ouverts.")) {
      box.checked = !add; return; }
    box.disabled = true; followMsg.textContent = "Enregistrement…";
    try {
      const r = await fetch("/api/leaders", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ wallet, on: add, token: D.ui_token }) });
      const j = await r.json();
      if (!j.ok) { followMsg.textContent = "⚠ " + (j.error || "refusé"); box.checked = !add; box.disabled = false; return; }
      followMsg.textContent = add ? "Ajouté : ses prochains ordres seront copiés." : "Retiré.";
      setTimeout(() => location.reload(), 1500);
    } catch (e) { followMsg.textContent = "⚠ bot injoignable"; box.checked = !add; box.disabled = false; }
  });
  return box;
};
const cardCells = c => c ? [
  el("td", { class: "num" }, c.trades), el("td", { class: "num" }, c.markets == null ? "—" : c.markets),
  el("td", { class: "num" }, c.resolved ? c.resolved + " · " + pct(c.wins / c.resolved) : "—"),
  el("td", { class: "num " + (c.roi == null ? "" : tone(c.roi)) }, c.roi == null ? "—" : (c.roi > 0 ? "+" : c.roi < 0 ? "−" : "") + Math.abs(Math.round(c.roi * 100)) + " %"),
  el("td", { class: "num " + (c.copy_roi == null ? "" : tone(c.copy_roi)) }, c.copy_roi == null ? "—" :
    (c.copy_roi > 0 ? "+" : c.copy_roi < 0 ? "−" : "") + Math.abs(Math.round(c.copy_roi * 100)) + " % · " + c.copy_n + " paris"),
  el("td", { class: "num" }, money(c.avg) + " · méd. " + money(c.med)), el("td", { class: "num " + tone(c.pnl) }, (c.pnl > 0 ? "+" : "") + money(c.pnl)),
  el("td", { class: "num" }, ago(c.last))] : [el("td", { class: "num muted", colspan: 8 }, "fiche en cours de calcul")];
const head30 = ["Ordres (" + D.scout.days + " j)", "Marchés joués", "Terminés · réussite", "Rentabilité (1 $ partout)", "Copiable (1 $, 20–70 %)", "Mise moyenne", "Gains (" + D.scout.days + " j)", "Dernier pari"];
const leaders = el("div", { class: "card" }, el("h2", {}, "Par compte copié"),
  el("div", { class: "muted", style: "font-size:13px;margin-bottom:10px" },
    "Case cochée = compte copié. Leur activité sur Polymarket (" + D.scout.days + " derniers jours), puis ce que donnent nos copies. " +
    "Ordres : achats et ventes, un pari en compte souvent plusieurs. Marchés joués : positions différentes achetées. " +
    "Terminés : positions réglées ou revendues, avec la part de gagnantes. " +
    "Rentabilité (1 $ partout) : ce qu'aurait rapporté 1 $ misé sur chacune de ses positions terminées, comme le fait le bot, " +
    "quelle que soit sa propre mise (+10 % = 10 $ gagnés pour 100 $ misés). " +
    "Copiable : la même, sur ses seules positions achetées entre " + Math.round(((D.settings || {}).min_price || .2) * 100) + " et " +
    Math.round(((D.settings || {}).max_price || .7) * 100) + " % (celles que le bot copie) : c'est le chiffre le plus proche de ce que rapporte sa copie."),
  el("div", { class: "scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, el("th", {}, ""), el("th", {}, "Compte"), ...head30.map(h => el("th", { class: "num" }, h)),
      ...["Nos copies", "Notre résultat", "En cours", "Délai"].map(h => el("th", { class: "num" }, h)))),
    el("tbody", {}, ...D.leaders.map(r => el("tr", {}, el("td", {}, toggle(r.wallet, true)), el("td", {}, profile(r.wallet, r.name)),
        ...cardCells(r.card), el("td", { class: "num" }, r.copies),
        el("td", { class: "num " + tone(r.pnl) }, r.closed ? usd(r.pnl, true) + " · " + r.wins + "/" + r.closed : "—"),
        el("td", { class: "num" }, r.open), el("td", { class: "num" }, r.lag == null ? "—" : Math.round(r.lag) + " s")))))),
  followEditable ? null : el("div", { class: "muted", style: "font-size:12px;margin-top:8px" }, "Pour cocher ou décocher, ouvre la page via le bot : ",
    el("a", { href: "http://127.0.0.1:8790/" + (SIM ? "" : "reel") }, "http://127.0.0.1:8790/" + (SIM ? "" : "reel"))),
  followMsg);

const R = D.scout.rules || {};
const scoutCard = el("div", { class: "card" }, el("h2", {}, "Comptes au même profil à ajouter"),
  el("div", { class: "muted", style: "font-size:13px;margin-bottom:10px" },
    D.scout.ts ? "Mis à jour " + ago(D.scout.ts) + " · " + D.scout.scanned + " comptes des classements du mois et de la semaine passés en revue. " +
      "Retenus : rentables sur " + D.scout.days + " jours, au moins " + Math.round((R.min_win || 0) * 100) + " % de réussite sur " + (R.min_resolved || 0) +
      " paris réglés, actifs au moins " + (R.min_days || 0) + " jours, mise médiane de " + (R.med_min || 0) + " à " + (R.med_max || 0) +
      " $, au moins " + Math.round((R.min_mid || 0) * 100) + " % d'achats entre 20 et 70 %, un pari dans les " + (R.max_idle_h || 0) + " h. Triés par rentabilité copiable. " +
      "Les résultats passés ne garantissent rien."
      : "Premier repérage en cours (quelques minutes), la liste apparaîtra ici."));
if (D.scout.ts && !D.scout.candidates.length) scoutCard.append(el("div", { class: "empty" }, "Aucun nouveau compte ne colle au profil pour l'instant."));
else if (D.scout.candidates.length) scoutCard.append(el("div", { class: "scroll" }, el("table", {},
  el("thead", {}, el("tr", {}, el("th", {}, "Copier"), el("th", {}, "Compte"), ...head30.map(h => el("th", { class: "num" }, h)), el("th", {}, "Sujets"))),
  el("tbody", {}, ...D.scout.candidates.map(c => el("tr", {}, el("td", {}, toggle(c.wallet, false)), el("td", {}, profile(c.wallet, c.name)),
    ...cardCells(c), el("td", { class: "muted", style: "font-size:12px" },
      el("div", { title: (c.topics || []).join(" · "), style: "width:300px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" },
        (c.topics || []).join(" · ")))))))));
const skips = Object.entries(D.skips).sort((a, b) => b[1] - a[1]);
const skipCard = el("div", { class: "card" }, el("h2", {}, "Ordres non copiés"),
  skips.length ? el("table", {}, el("tbody", {}, ...skips.map(([k, v]) => el("tr", {}, el("td", {}, k), el("td", { class: "num" }, v)))))
               : el("div", { class: "empty" }, "Aucun pour l'instant."),
  el("div", { class: "muted", style: "margin-top:10px;font-size:12px" },
     "Règles : ordre ≥ " + D.settings.min_cash + " $, entre " + Math.round(((D.settings || {}).min_price || .2) * 100) + " et " + Math.round(((D.settings || {}).max_price || .7) * 100) +
     "¢, vu moins de " + D.settings.max_lag + " s après lui, match pas commencé, " +
     (D.settings.max_market ? D.settings.max_market + " $ max par marché, pas de crypto 5/15 min" : "") + " ; écart de prix max " + Math.round(D.settings.slippage * 100) + "¢ à l'achat comme à la vente." +
     (SIM ? "" : " Réel : " + D.settings.stake + " $ par mise, " + D.settings.max_day + " $ par jour au maximum.")));

// ---- positions en cours
const pctOf = v => v == null ? "—" : Math.round(v * 100) + " %";
const openCard = el("div", { class: "card" }, el("h2", {}, "Paris en cours (" + D.open.length + ")"),
  el("div", { class: "muted", style: "font-size:13px;margin-bottom:10px" },
    "Notre pari : l'issue achetée. Payé : notre prix d'achat. Cote actuelle : la probabilité affichée par Polymarket " +
    "(en vert si elle a monté depuis notre achat). Revente : ce qu'un acheteur paierait tout de suite. Rafraîchi toutes les minutes."));
if (!D.open.length) openCard.append(el("div", { class: "empty" }, "Aucun pari en cours."));
else openCard.append(el("div", { class: "scroll" }, el("table", {},
  el("thead", {}, el("tr", {}, ...["Compte", "Marché", "Notre pari", "Misé", "Payé", "Cote actuelle", "Son prix", "Revente", "Latent", "Depuis"].map((h, i) => el("th", { class: i > 2 ? "num" : "" }, h)))),
  el("tbody", {}, ...D.open.map(p => { const lat = p.bid == null ? null : p.shares * p.bid - p.cost;
    return el("tr", {}, el("td", {}, p.leader), el("td", {}, link(p.slug, p.title),
        p.sell_floor ? el("div", { class: "muted", style: "font-size:12px" }, "⏳ vente en attente (≥ " + cents(p.sell_floor) + ")") : null),
      el("td", {}, p.outcome), el("td", { class: "num" }, usd(p.cost) + (p.buys > 1 ? " (" + p.buys + "×)" : "")),
      el("td", { class: "num" }, pctOf(p.paid)),
      el("td", { class: "num " + (p.odds == null ? "" : tone(Math.round(p.odds * 100) - Math.round(p.paid * 100))) }, el("b", {}, pctOf(p.odds))),
      el("td", { class: "num" }, pctOf(p.leader_price)),
      el("td", { class: "num" }, pctOf(p.bid)), el("td", { class: "num " + (lat == null ? "" : tone(lat)) }, lat == null ? "—" : usd(lat, true)),
      el("td", { class: "num" }, when(p.ts))); })))));
app.append(chart(D.curve), openCard, leaders, scoutCard, skipCard);

// ---- terminés + journal
const doneCard = el("div", { class: "card" }, el("h2", {}, "Derniers paris terminés"));
if (!D.closed.length) doneCard.append(el("div", { class: "empty" }, "Aucun pour l'instant."));
else doneCard.append(el("div", { class: "scroll" }, el("table", {},
  el("thead", {}, el("tr", {}, ...["Compte", "Marché", "Issue", "Issue du pari", "Misé", "Récupéré", "Résultat", "Le"].map((h, i) => el("th", { class: i > 3 ? "num" : "" }, h)))),
  el("tbody", {}, ...D.closed.map(c => el("tr", {}, el("td", {}, c.leader), el("td", {}, link(c.slug, c.title)),
    el("td", {}, c.outcome), el("td", {}, c.how === "gagné" ? "✓ gagné" : c.how === "perdu" ? "✗ perdu" : "↗ vendu"),
    el("td", { class: "num" }, usd(c.cost)), el("td", { class: "num" }, usd(c.proceeds)),
    el("td", { class: "num " + tone(c.pnl) }, usd(c.pnl, true)), el("td", { class: "num" }, when(c.ts))))))));
const logCard = el("div", { class: "card" }, el("h2", {}, "Journal"),
  D.log.length ? el("div", { class: "log" }, ...D.log.map(l => el("div", {}, l))) : el("div", { class: "empty" }, "Rien pour l'instant."));
app.append(doneCard, logCard);
</script>
</body>
</html>
"""


def offline_copy(page: str, token: str) -> str:
    """Photo d'une page pour /tableau : sans le jeton du bouton, sans bouton ni rechargement automatique."""
    if token:
        page = page.replace(json.dumps(token), '""')
    page = page.replace('"ui_token": ""', '"ui_token": "", "offline": true', 1)
    return page.replace('<meta http-equiv="refresh" content="15">\n', "", 1)
