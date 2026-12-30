import tempfile
import unittest
from pathlib import Path

from radar import copytrade as ct

P = "0xe8ca3f758c93f44f3ec210542ab78afb7c0bcccb"  # Parkan312
NOW = 1797600000


def act(ts, cash, price, side="BUY", token="T1", cid="C1", tx=None):
    return {"type": "TRADE", "timestamp": ts, "usdc_size": cash, "size": cash / price, "price": price, "side": side,
            "token_id": token, "condition_id": cid, "outcome": "Namibia", "title": "Nepal vs Namibia",
            "event_slug": "crint", "transaction_hash": tx or f"0x{ts}{token}{side}"}


BOOK = {"asks": [{"price": "0.47", "size": "1"}, {"price": "0.49", "size": "100"}, {"price": "0.60", "size": "100"}],
        "bids": [{"price": "0.55", "size": "100"}, {"price": "0.40", "size": "100"}]}
LOW_BIDS = {"asks": BOOK["asks"], "bids": [{"price": "0.40", "size": "100"}]}
OPEN = {"closed": False, "acceptingOrders": True, "gameStartTime": "2026-12-25 03:15:00+00"}


class FakeTrader:
    def __init__(self, bid=0.55):
        self.orders, self.bid = [], bid

    def order(self, token, side, amount, price):
        self.orders.append((token, side, amount, price))
        if side == "BUY":
            return {"success": True, "makingAmount": str(amount), "takingAmount": str(amount / 0.49)}
        if self.bid < price:
            return {"success": True, "makingAmount": "0", "takingAmount": "0"}
        return {"success": True, "makingAmount": str(amount), "takingAmount": str(amount * self.bid)}


def run(st, acts, now=NOW, market=OPEN, trader=None, book=BOOK):
    return ct.check(now, st, fetch=lambda w: acts if w == P else [], get_market=lambda c: market,
                    get_book=lambda t: book, trader=trader, leaders=ct.LEADERS)


class TestCopie(unittest.TestCase):
    def setUp(self):
        self.st = ct.load_state(Path("/nonexistent/x.json"))
        self.hist = [act(NOW - 3000, 50, 0.48, token="OLD")]
        run(self.st, self.hist, now=NOW - 60)  # premier passage : l'historique n'est pas copié
        self.assertEqual(self.st["books"]["sim"]["open"], {})

    def test_plafond_par_marche_et_crypto_courte(self):
        tr = FakeTrader()
        seen = list(self.hist)
        for i in range(5):  # 5 renforts du même pari, chacun vu à son passage
            seen.insert(0, act(NOW + 10 * i, 50, 0.48, tx=f"0x{i}"))
            run(self.st, seen, now=NOW + 10 * i + 2, trader=tr)
        pos = self.st["books"]["sim"]["open"][f"{P}|T1"]
        self.assertEqual(pos["buys"], 3)  # 3 $ max sur ce marché
        self.assertEqual(sum(p["cost"] for p in self.st["books"]["live"]["open"].values()) <= ct.MAX_MARKET + 1e-9, True)
        a = act(NOW + 60, 50, 0.48, token="T7", cid="C7")
        a.update(event_slug="btc-updown-5m-1797672000", title="Bitcoin Up or Down - December 19, 11:20AM-11:25AM ET")
        b = act(NOW + 60, 50, 0.48, token="T8", cid="C8")
        b.update(event_slug="eth-up-or-down", title="Ethereum Up or Down - December 19, 4:15AM-4:30AM ET")
        run(self.st, [a, b] + seen, now=NOW + 62, trader=tr)
        self.assertNotIn(f"{P}|T7", self.st["books"]["sim"]["open"])
        self.assertNotIn(f"{P}|T8", self.st["books"]["sim"]["open"])
        self.assertEqual(self.st["stats"]["skips"].get("crypto 5/15 min"), 2)
        self.assertFalse(ct.short_crypto({"event_slug": "bitcoin-up-or-down-december-19-2am-et",
                                          "title": "Bitcoin Up or Down - December 19, 2AM ET"}))  # l'horaire reste copié

    def test_chaque_achat_copie_renforts_compris_sans_doublon(self):
        a1 = act(NOW - 4, 50, 0.48)
        run(self.st, [a1] + self.hist)
        [pos] = self.st["books"]["sim"]["open"].values()
        self.assertAlmostEqual(pos["cost"], 1.0)
        self.assertLess(pos["cost"] / pos["shares"], 0.49 + 1e-9)  # vrai prix du carnet, ≤ son prix + 3 pts
        run(self.st, [a1] + self.hist, now=NOW + 5)  # même ordre revu : pas recopié
        self.assertEqual(pos["buys"], 1)
        a2 = act(NOW + 6, 80, 0.50)
        run(self.st, [a2, a1] + self.hist, now=NOW + 10)  # il renforce : on suit
        self.assertEqual(pos["buys"], 2)
        self.assertAlmostEqual(pos["cost"], 2.0)
        self.assertEqual(self.st["books"]["live"]["open"], {})  # pas de réel sans trader

    def test_compte_inactif_pas_relu_en_boucle(self):
        """Son dernier ordre a plus de 24 h : signalé une fois, pas à chaque passage, même après une lecture ratée."""
        a = act(NOW, 50, 0.48)
        run(self.st, [a] + self.hist, now=NOW + 5)
        n = len(self.st["log"])

        def ko(w):
            raise OSError("réseau")
        for i in range(4):
            t = NOW + 90000 + 5 * i
            if i == 2:
                ct.check(t, self.st, fetch=ko, get_market=lambda c: OPEN, get_book=lambda k: BOOK, leaders=ct.LEADERS)
            else:
                run(self.st, [a] + self.hist, now=t)
        self.assertEqual(len(self.st["log"]), n)
        self.assertNotIn("ordre trop ancien", self.st["stats"]["skips"])
        run(self.st, [act(NOW + 90100, 50, 0.48, token="T2", cid="C2"), a] + self.hist, now=NOW + 90102)
        self.assertIn(f"{P}|T2", self.st["books"]["sim"]["open"])  # il rejoue : copié normalement
        run(self.st, [act(NOW + 90100, 50, 0.48, token="T2", cid="C2"), a] + self.hist, now=NOW + 90110)
        self.assertEqual(len(self.st["fills"]), 1)  # le vieil ordre n'est plus relu : oublié

    def test_journal_nettoye_une_seule_fois(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            vieux = [f"30/12 11:13:{s} ignoré (ordre vu {s} s après) : X achète « Y » 9 $ à 58% · Z" for s in (48, 53, 58)]
            p.write_text(json.dumps({"log": ["a"] + vieux + ["b"], "stats": {"skips": {"ordre trop ancien": 900, "prix hors 20–70¢": 800, "marché fermé": 2}}}))
            st = ct.load_state(p)
            self.assertEqual(st["log"], ["a", vieux[0], "b"])
            self.assertEqual(st["stats"]["skips"], {"marché fermé": 2})
            st["stats"]["skips"]["ordre trop ancien"] = 1
            ct.save_state(st, p)
            self.assertEqual(ct.load_state(p)["stats"]["skips"]["ordre trop ancien"], 1)

    def test_tes_propres_ordres(self):
        """Tes achats et ventes sont annoncés (👤), une fois chacun ; ceux du bot (1 $) ne le sont pas deux fois."""
        me = [act(NOW - 4000, 20, 0.4, token="OLD")]
        self.assertEqual(ct.my_trades(NOW - 60, self.st, "0xme", fetch=lambda w: me), [])  # premier passage
        buy = act(NOW - 5, 25, 0.5, token="M1")
        [msg] = ct.my_trades(NOW, self.st, "0xme", fetch=lambda w: [buy] + me)
        self.assertIn("Achat", msg)
        self.assertIn("25.00 $", msg)
        self.assertEqual(ct.my_trades(NOW + 30, self.st, "0xme", fetch=lambda w: [buy] + me), [])  # pas deux fois
        sell = act(NOW + 40, 30, 0.6, side="SELL", token="M1")
        [msg] = ct.my_trades(NOW + 60, self.st, "0xme", fetch=lambda w: [sell, buy] + me)
        self.assertIn("Vente", msg)
        ct.mark_bot(self.st, "B1", NOW + 70)  # ordre réel du bot sur B1
        bot = act(NOW + 70, 1, 0.5, token="B1")
        self.assertEqual(ct.my_trades(NOW + 90, self.st, "0xme", fetch=lambda w: [bot, sell, buy] + me), [])

    def test_filtres(self):
        cases = [act(NOW - 4, 5, 0.48), act(NOW - 4, 50, 0.85, token="T2"), act(NOW - 4, 50, 0.10, token="T3"),
                 act(NOW - 100, 50, 0.48, token="T4")]  # petite mise, prix hors 20–70¢ (×2), vu 100 s après
        run(self.st, cases)
        self.assertEqual(self.st["books"]["sim"]["open"], {})
        self.assertTrue(any("vu 100 s après" in line for line in self.st["log"]))
        run(self.st, [act(NOW + 1, 50, 0.48, token="T5")], now=NOW + 5,
            market=dict(OPEN, gameStartTime="2026-12-18 03:15:00+00"))
        self.assertEqual(self.st["books"]["sim"]["open"], {})
        self.assertTrue(any("commencé" in line for line in self.st["log"]))

    def test_trop_cher_dans_le_carnet(self):
        run(self.st, [act(NOW - 4, 50, 0.40)])  # plafond 43 % : rien dans le carnet en dessous
        self.assertEqual(self.st["books"]["sim"]["open"], {})

    def test_reel_un_dollar_et_plafond_du_jour(self):
        tr = FakeTrader()
        acts = [act(NOW - 4, 50, 0.48, token=f"T{i}", cid=f"C{i}") for i in range(22)]
        msgs = run(self.st, acts, trader=tr)
        self.assertEqual(len(tr.orders), 20)  # 20 $ par jour au plus
        self.assertTrue(all(o[1] == "BUY" and o[2] == 1.0 and o[3] == 0.51 for o in tr.orders))
        self.assertEqual(len(self.st["books"]["live"]["open"]), 20)
        self.assertEqual(len(self.st["books"]["sim"]["open"]), 22)
        self.assertTrue(msgs[0].startswith("🤖 <b>Copie de Parkan312</b>"))

    def test_plafond_absolu_avant_envoi(self):
        with self.assertRaises(RuntimeError):
            ct.LiveTrader.order(object(), "T1", "BUY", 2.0, 0.5)

    def test_il_vend_on_vend_a_3_points_pres(self):
        tr = FakeTrader(bid=0.55)
        run(self.st, [act(NOW - 4, 50, 0.48)], trader=tr)
        msgs = run(self.st, [act(NOW + 20, 60, 0.56, side="SELL")], now=NOW + 25, trader=tr)
        self.assertEqual(self.st["books"]["sim"]["open"], {})
        self.assertEqual(self.st["books"]["live"]["open"], {})
        self.assertEqual(tr.orders[-1][1:], ("SELL", tr.orders[-1][2], 0.53))  # plancher = son prix − 3 points
        self.assertGreater(self.st["books"]["sim"]["closed"][0]["pnl"], 0)
        self.assertIn("Vente", msgs[-1])

    def test_vente_en_attente_puis_reessai(self):
        tr = FakeTrader(bid=0.40)
        run(self.st, [act(NOW - 4, 50, 0.48)], trader=tr)
        sell = act(NOW + 20, 60, 0.50, side="SELL")
        run(self.st, [sell], now=NOW + 25, trader=tr, book=LOW_BIDS)  # acheteurs à 40 % < plancher 47 %
        for b in ("sim", "live"):
            [pos] = self.st["books"][b]["open"].values()
            self.assertEqual(pos["sell_floor"], 0.47)
        run(self.st, [sell], now=NOW + 30, trader=tr, book=BOOK)  # trop tôt pour réessayer
        self.assertEqual(len(self.st["books"]["sim"]["open"]), 1)
        tr.bid = 0.55
        run(self.st, [sell], now=NOW + 50, trader=tr, book=BOOK)  # 20 s plus tard : le carnet est remonté
        self.assertEqual(self.st["books"]["sim"]["open"], {})
        self.assertEqual(self.st["books"]["live"]["open"], {})

    def test_resolution(self):
        run(self.st, [act(NOW - 4, 50, 0.48)])
        ct.settle(NOW, self.st, get_markets=lambda ids: [{"closed": True, "outcomePrices": '["0", "1"]',
                                                          "clobTokenIds": '["T0", "T1"]'}])
        [c] = self.st["books"]["sim"]["closed"]
        self.assertEqual(c["how"], "gagné")
        self.assertAlmostEqual(c["pnl"], c["shares"] - 1.0)
        self.assertIn("1 paris terminés, 1 gagnants", ct.summary(self.st, False))

    def test_tableaux_de_bord(self):
        from radar import dashboard
        tr = FakeTrader()
        run(self.st, [act(NOW - 4, 50, 0.48), act(NOW - 4, 50, 0.48, token="T9", cid="C9")], trader=tr)
        ct.settle(NOW + 60, self.st, get_markets=lambda ids: [{"closed": True, "outcomePrices": '["0", "1"]',
                                                               "clobTokenIds": '["T0", "T1"]'}])
        self.st["books"]["sim"]["open"][f"{P}|T9"]["title"] = "</script><b>piège</b>"
        settings = {"leaders": ct.LEADERS, "poll": 5, "max_day": 20, "stake": 1, "min_cash": 10, "min_price": .2,
                    "max_price": .7, "slippage": .03, "max_lag": 90}
        page = dashboard.render(self.st, NOW + 60, book="sim", prices={"T9": 0.5}, settings=settings)
        self.assertNotIn("</script><b>", page)  # le titre ne peut pas sortir du bloc de données
        sim = dashboard.build(self.st, NOW + 60, "sim", True, False, {"T9": 0.5}, settings, 2)
        live = dashboard.build(self.st, NOW + 60, "live", True, False, {"T9": 0.5}, settings, 2)
        self.assertEqual((sim["stats"]["closed"], sim["stats"]["open"]), (1, 1))
        self.assertEqual((live["stats"]["closed"], live["stats"]["open"]), (1, 1))
        self.assertEqual(sim["leaders"][0]["copies"], 2)
        self.assertEqual(live["lag"], 4)
        gone = {**settings, "leaders": {}}  # compte retiré : masqué en simulation, toujours visible en réel
        sim2 = dashboard.build(self.st, NOW + 60, "sim", True, False, {"T9": 0.5}, gone, 2)
        live2 = dashboard.build(self.st, NOW + 60, "live", True, False, {"T9": 0.5}, gone, 2)
        self.assertEqual((sim2["stats"]["closed"], sim2["stats"]["open"], sim2["curve"]), (0, 0, []))
        self.assertEqual((sim2["hidden"]["closed"], sim2["hidden"]["open"]), (1, 1))
        self.assertEqual((live2["stats"]["closed"], live2["stats"]["open"]), (1, 1))
        self.assertEqual(sim["hidden"]["closed"], 0)
        self.assertTrue(all(not l.split(" ", 2)[2].startswith("réel") for l in sim["log"]))
        self.assertTrue(all(not l.split(" ", 2)[2].startswith("sim") for l in live["log"]))
        with tempfile.TemporaryDirectory() as d:
            ct.write_dashboard(self.st, NOW, False, {}, Path(d))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["tableau-reel.html", "tableau-simulation.html", "ui_token"])

    def test_arret_d_urgence(self):
        with tempfile.TemporaryDirectory() as d:
            old = ct.STOP_FLAG, ct.STATE
            ct.STOP_FLAG, ct.STATE = Path(d) / "STOP", Path(d) / "s.json"
            try:
                ct.STOP_FLAG.touch()
                self.assertEqual(ct.run(NOW), [])
                self.assertFalse(ct.STATE.exists())
            finally:
                ct.STOP_FLAG, ct.STATE = old


if __name__ == "__main__":
    unittest.main()


class TestCote(unittest.TestCase):
    def test_cote_comme_polymarket(self):
        """La cote est celle de NOTRE issue, pas le dernier prix payé du marché (qui peut porter sur l'autre issue)."""
        from radar import copytrade as ct
        m = {"clobTokenIds": '["over", "under"]', "outcomePrices": '["0.9995", "0.0005"]'}
        self.assertEqual(ct.odds_of(m, "under"), 0.0005)
        self.assertEqual(ct.odds_of(m, "over"), 0.9995)
        self.assertIsNone(ct.odds_of(m, "autre"))
        self.assertIsNone(ct.odds_of({}, "under"))
