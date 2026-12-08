import unittest

from radar import sitewatch as sw

ROADMAP = """> For the complete documentation index, see [llms.txt](https://docs.variational.io/llms.txt).
* [x] Omni public mainnet launch
* [ ] Enable API trading
* [ ] Launch of the $VAR token
"""
API = "## Trading API\nThe trading API is still in development, and is not yet available to any users. [form](https://variational.typeform.com/api-request)"
TOKEN = "# $VAR\n\n**The Variational token ($VAR) will be launched in Q4 2026.**\n\nLast updated: December 1st, 2026\n"
INDEX = "- [$VAR](https://docs.variational.io/token/usdvar.md)\n- [Trading](https://docs.variational.io/omni/trading.md)\n"
APP_BASE = "https://omni.example"
INDEX_HTML = '<script>import("/_app/immutable/entry/app.AAA.js")</script>'
APP_JS = 'import"../chunks/X1.js";import{n}from"../chunks/X2.js";'
MAIN = 'const n=[()=>import("../nodes/0.N0.js"),()=>import("../nodes/2.N2.js")];Ir={"/(app)":[3,[2]],"/(app)/api-keys":[5,[2]],"/(app)/points":[9,[2]]};'
NODE2 = ('const v_=new Date("2026-12-01T00:00:00Z"),mr=new Date("2027-02-27T00:00:00Z");'
         'we=[{id:21,title:"Rewards Week #21",start:new Date("2026-12-30T00:00:01Z"),end:new Date("2027-01-06T00:00:01Z")}];')


def site(kind, url, **kw):
    return {"id": f"t:{kind}", "name": f"Test {kind}", "kind": kind, "url": url, "link": url, **kw}


SITES = [site("checklist", "u/roadmap"), site("phrases", "u/api", phrases=["not yet available to any users"]),
         site("page", "u/token"), site("index", "u/llms"), site("app", APP_BASE)]


def pages(**over):
    p = {"u/roadmap": ROADMAP, "u/api": API, "u/token": TOKEN, "u/llms": INDEX,
         f"{APP_BASE}/": INDEX_HTML, f"{APP_BASE}/_app/immutable/entry/app.AAA.js": APP_JS,
         f"{APP_BASE}/_app/immutable/chunks/X1.js": "datadog", f"{APP_BASE}/_app/immutable/chunks/X2.js": MAIN,
         f"{APP_BASE}/_app/immutable/nodes/0.N0.js": "", f"{APP_BASE}/_app/immutable/nodes/2.N2.js": NODE2}
    p.update(over)
    return p.__getitem__


class TestVeilleDeSites(unittest.TestCase):
    def test_premier_passage_silencieux_puis_rien_si_inchange(self):
        seen = {}
        self.assertEqual(sw.check(seen, 1000, pages(), SITES), [])
        self.assertEqual(len([k for k in seen if k.startswith("site:")]), 5)
        self.assertEqual(sw.check(seen, 2000, pages(), SITES), [])
        self.assertEqual(seen["site:t:app"]["ts"], 2000)

    def test_changements_signales(self):
        seen = {}
        sw.check(seen, 1000, pages(), SITES)
        node2 = NODE2.replace("];", ',{id:22,title:"Rewards Week #22",start:new Date("2027-01-06T00:00:01Z"),'
                                     'end:new Date("2027-01-13T00:00:01Z")}];') + 'const cut=new Date("2026-12-20T00:00:00Z");'
        main = MAIN.replace('"/(app)/points":[9,[2]]', '"/(app)/points":[9,[2]],"/(app)/claim":[10,[2]]')
        new = pages(**{
            "u/roadmap": ROADMAP.replace("[ ] Enable API trading", "[x] Enable API trading"),
            "u/api": "## Trading API\nThe trading API is live.",
            "u/token": TOKEN.replace("Last updated", "First cutoff: December 20, 2026.\n\nLast updated"),
            "u/llms": INDEX + "- [Claim](https://docs.variational.io/token/claim.md)\n",
            f"{APP_BASE}/_app/immutable/chunks/X2.js": main,
            f"{APP_BASE}/_app/immutable/nodes/2.N2.js": node2})
        out = dict(sw.check(seen, 2000, new, SITES))
        self.assertIn("« Enable API trading » : à faire → faite ✅", out["site:t:checklist"])
        self.assertIn("« not yet available to any users » : a disparu", out["site:t:phrases"])
        self.assertIn("+ First cutoff: December 20, 2026.", out["site:t:page"])
        self.assertIn("Nouvelle page : Claim", out["site:t:index"])
        self.assertIn("Nouvelle page dans l'app : /(app)/claim", out["site:t:app"])
        self.assertIn("Nouvelle date dans le code : 2026-12-20", out["site:t:app"])
        self.assertIn("se termine désormais le 2027-01-13 (avant : 2027-01-06)", out["site:t:app"])
        self.assertNotIn("2027-01-13 (…", out["site:t:app"])  # les semaines du calendrier ne sont pas listées une à une
        self.assertEqual(sw.check(seen, 3000, new, SITES), [])  # déjà signalé

    def test_seule_la_date_de_mise_a_jour_change(self):
        seen = {}
        sw.check(seen, 1000, pages(), SITES)
        out = dict(sw.check(seen, 2000, pages(**{"u/token": TOKEN.replace("December 1st", "December 9th")}), SITES))
        self.assertIn("Last updated: December 9th, 2026", out["site:t:page"])

    def test_site_en_panne_garde_l_ancien_etat(self):
        seen = {}
        sw.check(seen, 1000, pages(), SITES)

        def broken(url):
            if url == "u/roadmap":
                raise OSError("down")
            return pages()(url)
        self.assertEqual(sw.check(seen, 2000, broken, SITES), [])
        self.assertEqual(seen["site:t:checklist"]["ts"], 2000)
        out = dict(sw.check(seen, 3000, pages(**{"u/roadmap": ROADMAP.replace("[ ] Launch", "[x] Launch")}), SITES))
        self.assertIn("Launch of the $VAR token", out["site:t:checklist"])

    def test_annonces_telegram(self):
        def post(n, body):
            return (f'<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" '
                    f'data-post="chan/{n}"><div class="tgme_widget_message_text js-message_text" dir="auto">{body}'
                    f'</div><time datetime="2026-12-07T14:13:04+00:00">14:13</time></div></div>')
        base = post(477, "New announcement from a in Discord:<br/><br/>$LRCX perps are now live. Listing ≠ endorsement.")
        tg = [site("telegram", "u/tg", skip=["Listing ≠ endorsement"])]
        seen = {}
        self.assertEqual(sw.check(seen, 1000, {"u/tg": base}.__getitem__, tg), [])
        new = (base + post(478, "New announcement from a in Discord:<br/>$EURUSD swap is now live. Listing ≠ endorsement.")
               + post(479, "New announcement from b in Discord:<br/>The first cutoff is <b>December 20</b> &amp; TGE soon."
                           "<br/>X Post<br/>@ here"))
        [(key, text)] = sw.check(seen, 2000, {"u/tg": new}.__getitem__, tg)
        self.assertIn("Annonce n° 479 : The first cutoff is December 20 &amp; TGE soon.", text)
        self.assertNotIn("EURUSD", text)
        self.assertNotIn("X Post", text)
        self.assertEqual(sw.check(seen, 3000, {"u/tg": new}.__getitem__, tg), [])

    def test_sous_index_gitbook_ignores(self):
        idx = [site("index", "u/llms")]
        seen = {}
        sw.check(seen, 1000, pages(), idx)
        seen["site:t:index"]["snap"]["https://docs.variational.io/omni/llms.txt"] = "Omni"  # ancien état qui en contient
        new = "- [Token](https://docs.variational.io/token/llms.txt)\n" + INDEX
        self.assertEqual(sw.check(seen, 2000, pages(**{"u/llms": new}), idx), [])
        out = dict(sw.check(seen, 3000, pages(**{"u/llms": new + "- [Claim](https://docs.variational.io/token/claim.md)\n"}), idx))
        self.assertIn("Nouvelle page : Claim", out["site:t:index"])
        self.assertNotIn("Token", out["site:t:index"])

    def test_lien_markdown_nettoye(self):
        snap = sw.snap_checklist("* [x] Enable read-only [Omni API](https://x/api.md)\n")
        self.assertEqual(snap, {"Enable read-only Omni API": True})


if __name__ == "__main__":
    unittest.main()
