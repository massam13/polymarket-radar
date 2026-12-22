"""Veille de sites : signale ce qui change sur des pages publiques qui annoncent un événement avant les marchés.

Cas de départ (07/12/26) : « Will Variational launch a token by December 31, 2026? ». La doc et le code de l'app
Omni ont montré l'inscription à l'airdrop $VAR (ouverte le 01/12, fin le 27/02/27) et la page de clés API, réservée à
quelques comptes, avant toute grosse annonce. On suit donc :
- la feuille de route (cases « [ ] » qui passent à « [x] », ex. « Enable API trading », « Launch of the $VAR token ») ;
- la phrase « trading API … not yet available » de la page API (sa disparition = ouverture) ;
- la page $VAR (date limite du premier envoi, répartition équipe / investisseurs…) ;
- l'index de la doc (nouvelles pages : claim, tokenomics…) ;
- l'app Omni : nouvelles pages (/airdrop, /claim…) et nouvelles dates écrites dans le code ;
- le canal Telegram d'annonces, copie automatique des annonces du Discord, lisible sans compte (ajouté le 07/12) :
  chaque nouvelle annonce, sauf les simples cotations de marchés.

Au premier passage on enregistre l'état sans rien envoyer. Ensuite, une alerte par source qui a changé.
Pour ajouter un site : une entrée dans SITES (types : checklist, phrases, page, index, app, telegram).
"""
from __future__ import annotations

import html
import re
import urllib.request

UA = "Mozilla/5.0 (compatible; polymarket-radar)"
DOCS = "https://docs.variational.io"
MARKET = ("Variational token d'ici le 31/12", "https://polymarket.com/event/will-variational-launch-a-token-in-2025")

SITES = [
    {"id": "variational:roadmap", "name": "Variational · feuille de route", "kind": "checklist",
     "url": f"{DOCS}/getting-started/roadmap.md", "link": f"{DOCS}/roadmap", "market": MARKET},
    {"id": "variational:api", "name": "Variational · page API", "kind": "phrases",
     "url": f"{DOCS}/technical-documentation/api.md", "link": f"{DOCS}/technical-documentation/api", "market": MARKET,
     "phrases": ["not yet available to any users", "api-request", "soon be deprecated"]},
    {"id": "variational:token", "name": "Variational · page $VAR", "kind": "page",
     "url": f"{DOCS}/token/usdvar.md", "link": f"{DOCS}/token/usdvar", "market": MARKET},
    {"id": "variational:index", "name": "Variational · pages de la doc", "kind": "index",
     "url": f"{DOCS}/llms.txt", "link": DOCS, "market": MARKET},
    {"id": "variational:app", "name": "Variational · code de l'app Omni", "kind": "app",
     "url": "https://omni.variational.io", "link": "https://omni.variational.io", "market": MARKET},
    {"id": "variational:telegram", "name": "Variational · annonces (Discord, via Telegram)", "kind": "telegram",
     "url": "https://t.me/s/variational_io", "link": "https://t.me/variational_io", "market": MARKET,
     "skip": ["Listing ≠ endorsement", "New Market Listed", "Delisting Notice", "Market(s) Delisted"]},
]

MAX_LINES = 6  # lignes de détail par alerte


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def _unlink(s: str) -> str:
    """[texte](url) → texte, et espaces resserrés."""
    return " ".join(re.sub(r"\[\s*([^\]]*?)\s*\]\([^)]*\)", r"\1", s).split())


# --- Instantanés (JSON-sérialisables) -------------------------------------------------------------------------

def snap_checklist(text: str) -> dict[str, bool]:
    return {_unlink(m.group(2)): m.group(1).lower() == "x"
            for m in re.finditer(r"^\s*[*-] \[([ xX])\]\s*(.+?)\s*$", text, re.M)}


def snap_phrases(text: str, phrases: list[str]) -> dict[str, bool]:
    low = text.lower()
    return {p: p.lower() in low for p in phrases}


def snap_page(text: str) -> list[str]:
    """Lignes de texte utiles (sans l'en-tête GitBook ni les lignes vides)."""
    return [_unlink(line) for line in text.splitlines()
            if line.strip() and not line.startswith("> For the complete documentation index")]


def _subindex(url: str) -> bool:
    """Sous-index d'une rubrique (…/omni/llms.txt), ajoutés par GitBook le 08/12 : pas une vraie page."""
    return url.endswith("/llms.txt")


def snap_index(text: str) -> dict[str, str]:
    return {m.group(2): m.group(1) for m in re.finditer(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", text)
            if not _subindex(m.group(2))}


DATE = re.compile(r'new Date\("(\d{4}-\d{2}-\d{2})[^"]*"\)'
                  r'|"(\d{4}-\d{2}-\d{2})T\d{2}:\d{2}[^"]*"'
                  r'|((?:January|February|March|April|May|June|July|August|September|October|November|December)'
                  r" \d{1,2}(?:st|nd|rd|th)?, \d{4})")


def snap_app(base: str, fetch) -> dict:
    """App SvelteKit : pages déclarées et dates écrites en dur dans le code des pages."""
    index = fetch(base + "/")
    entry = re.search(r'"(/_app/immutable/entry/app\.[\w-]+\.js)"', index)
    if not entry:
        raise RuntimeError("point d'entrée de l'app introuvable")
    app = fetch(base + entry.group(1))
    main = ""
    for name in re.findall(r"\.\./chunks/([\w-]+\.js)", app):
        main = fetch(f"{base}/_app/immutable/chunks/{name}")
        if "../nodes/" in main:
            break
    else:
        raise RuntimeError("table des pages de l'app introuvable")
    routes = sorted(set(re.findall(r'"(/[^"]*)":\[\d', main)))
    dates: dict[str, str] = {}
    schedule: list[str] = []  # début / fin des semaines de récompenses et des compétitions (une nouvelle chaque semaine)
    for node in sorted(set(re.findall(r"\.\./nodes/(\d+\.[\w-]+\.js)", main))):
        code = fetch(f"{base}/_app/immutable/nodes/{node}")
        for m in DATE.finditer(code):
            d = next(g for g in m.groups() if g)
            ctx = re.sub(r"\s+", " ", code[max(0, m.start() - 90):m.start()])
            if re.search(r"(start|end)\s*:\s*$", ctx):
                schedule.append(d)
            else:
                dates.setdefault(d, re.sub(r"^[^ ]* ", "", ctx).strip())
    if not routes:
        raise RuntimeError("aucune page trouvée dans l'app")
    return {"routes": routes, "dates": dates, "schedule_end": max(schedule, default="")}


def snap_telegram(text: str, limit: int = 500) -> dict[str, str]:
    """Aperçu web d'un canal Telegram public (t.me/s/<canal>) : {numéro du message: texte}, 20 derniers messages."""
    out: dict[str, str] = {}
    for part in re.split(r'(?=<div class="tgme_widget_message_wrap)', text)[1:]:
        post = re.search(r'data-post="[^"/]+/(\d+)"', part)
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', part, re.S)
        if post:
            txt = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", body.group(1)))) if body else ""
            txt = re.sub(r"^\s*New announcement from \S+ in Discord:\s*", "", txt)
            txt = re.sub(r"\s*(X Post|@ ?here|@ ?everyone)\s*", " ", txt)
            out[post.group(1)] = _cut(" ".join(txt.split()), limit) or "(message sans texte : image, vidéo ou sondage)"
    return out


def snapshot(site: dict, fetch) -> object:
    kind = site["kind"]
    if kind == "app":
        return snap_app(site["url"], fetch)
    text = fetch(site["url"])
    if kind == "checklist":
        snap = snap_checklist(text)
    elif kind == "phrases":
        snap = snap_phrases(text, site["phrases"])
    elif kind == "page":
        snap = snap_page(text)
    elif kind == "index":
        snap = snap_index(text)
    elif kind == "telegram":
        snap = snap_telegram(text)
    else:
        raise ValueError(f"type inconnu : {kind}")
    if not snap:
        raise RuntimeError("page vide ou format inattendu")
    return snap


# --- Différences → lignes lisibles ---------------------------------------------------------------------------

def _cut(s: str, n: int = 180) -> str:
    return s if len(s) <= n else s[:n - 1] + "…"


def diff(kind: str, old, new, site: dict | None = None) -> list[str]:
    out: list[str] = []
    if kind == "checklist":
        for label, done in new.items():
            if label not in old:
                out.append(f"Nouvelle étape : « {label} » ({'faite' if done else 'à faire'})")
            elif old[label] != done:
                out.append(f"« {label} » : {'à faire → faite ✅' if done else 'faite → à faire'}")
        out += [f"Étape retirée : « {label} »" for label in old if label not in new]
    elif kind == "phrases":
        for p, here in new.items():
            if p in old and old[p] != here:
                out.append(f"« {p} » : {'apparaît' if here else 'a disparu'}")
    elif kind == "page":
        olds, news = set(old), set(new)
        out += [f"+ {_cut(line)}" for line in new if line not in olds and not line.startswith("Last updated")]
        out += [f"− {_cut(line)}" for line in old if line not in news and not line.startswith("Last updated")]
        upd = [line for line in new if line.startswith("Last updated") and line not in olds]
        if upd and not out:
            out.append(upd[0])
    elif kind == "index":
        out += [f"Nouvelle page : {title} ({url})" for url, title in new.items() if url not in old and not _subindex(url)]
        out += [f"Page retirée : {title}" for url, title in old.items() if url not in new and not _subindex(url)]
    elif kind == "telegram":
        last = max((int(k) for k in old), default=0)
        skip = (site or {}).get("skip", [])
        out += [f"Annonce n° {k} : {txt}" for k, txt in sorted(new.items(), key=lambda kv: int(kv[0]))
                if int(k) > last and not any(s in txt for s in skip)]
    elif kind == "app":
        out += [f"Nouvelle page dans l'app : {r}" for r in new["routes"] if r not in old["routes"]]
        out += [f"Page retirée de l'app : {r}" for r in old["routes"] if r not in new["routes"]]
        out += [f"Nouvelle date dans le code : {d} (… {_cut(ctx, 90)})"
                for d, ctx in new["dates"].items() if d not in old["dates"]]
        if new.get("schedule_end") != old.get("schedule_end"):
            out.append(f"Calendrier des semaines de récompenses / compétitions : se termine désormais le "
                       f"{new.get('schedule_end') or '?'} (avant : {old.get('schedule_end') or '?'})")
    return out


def message(site: dict, lines: list[str]) -> str:
    e = html.escape
    shown = lines[:MAX_LINES] + ([f"… et {len(lines) - MAX_LINES} autre(s)"] if len(lines) > MAX_LINES else [])
    parts = [f"🛰 <b>Changement repéré : {e(site['name'], quote=False)}</b>"] + [f"• {e(line, quote=False)}" for line in shown]
    parts.append(f'<a href="{e(site["link"])}">Voir la page</a>')
    if site.get("market"):
        label, url = site["market"]
        parts[-1] += f' · <a href="{e(url)}">Marché : {e(label, quote=False)}</a>'
    return "\n".join(parts)


def check(seen: dict, now: int, fetch=None, sites: list[dict] | None = None) -> list[tuple[str, str]]:
    """(clé, message) pour chaque site qui a changé depuis le dernier passage. Met à jour seen."""
    fetch = fetch or fetch_text
    out = []
    for site in SITES if sites is None else sites:
        key = f"site:{site['id']}"
        prev = seen.get(key)
        try:
            snap = snapshot(site, fetch)
        except Exception as e:
            print(f"::warning title=Veille de site KO::{site['name']} : {type(e).__name__}: {e}"[:300])
            if prev:
                prev["ts"] = now  # garder l'ancien état pour la prochaine comparaison
            continue
        if prev is not None:
            lines = diff(site["kind"], prev["snap"], snap, site)
            if lines:
                out.append((key, message(site, lines)))
        seen[key] = {"ts": now, "snap": snap}
    return out
