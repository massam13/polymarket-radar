import unittest

from radar import watch

W = "0xbad77c4805acd8e7abdac9ea8365c417ddf82879"


def act(ts, cash, price, outcome="Yes", side="BUY", typ="TRADE", title="Jensen Huang announced resignation or removal again by December 31, 2026?"):
    return {"type": typ, "timestamp": ts, "usdc_size": cash, "size": cash / price, "price": price, "side": side,
            "outcome": outcome, "condition_id": "0x602b", "title": title, "event_slug": "jensen-huang-out"}


class TestComptesSurveilles(unittest.TestCase):
    def test_premier_passage_silencieux_puis_nouveaux_achats(self):
        seen, acts = {}, [act(1000, 1892, 0.0547)]
        wl = {W: {"name": "blubb22", "note": "NVIDIA"}}
        self.assertEqual(watch.check(seen, 2000, lambda w: acts, wl), [])  # l'historique n'est pas renvoyé
        acts = [act(3000, 2500, 0.06), act(3010, 600, 0.061), act(3020, 10, 0.06, typ="REWARD"), act(900, 5000, 0.05)] + acts
        [(key, text)] = watch.check(seen, 3600, lambda w: acts, wl)
        self.assertIn("blubb22", text)
        self.assertIn("Achat « Yes » 3 100 $", text.replace(" ", " "))
        self.assertEqual(watch.check(seen, 4500, lambda w: acts, wl), [])  # déjà envoyé

    def test_surveillance_arretee_apres_la_date_de_fin(self):
        acts = [act(1000, 1892, 0.0547)]
        wl = {W: {"name": "x", "until": "2026-12-31"}}
        dec31 = 1798671600 + 23 * 3600  # 31/12/2026 23:00 heure de Paris
        seen = {f"watch:{W}": {"last": 0}}
        self.assertEqual(len(watch.check(seen, dec31, lambda w: acts, wl)), 1)  # encore surveillé le 31
        seen = {f"watch:{W}": {"last": 0}}
        self.assertEqual(watch.check(seen, dec31 + 3600, lambda w: acts, wl), [])  # 01/01 : ignoré

    def test_ventes_signalees_et_poussiere_ignoree(self):
        moves = watch.summarize([act(10, 800, 0.2, side="SELL"), act(11, 20, 0.05)], 0)
        self.assertEqual([m["side"] for m in moves], ["SELL"])

    def test_seuil_propre_a_un_compte(self):
        acts = [act(10, 12, 0.4), act(11, 5, 0.4, outcome="No")]
        self.assertEqual(watch.summarize(acts, 0), [])  # 12 $ < 50 $ par défaut
        self.assertEqual([m["cash"] for m in watch.summarize(acts, 0, 10)], [12])
        seen = {f"watch:{W}": {"last": 0}}
        self.assertEqual(len(watch.check(seen, 100, lambda w: acts, {W: {"name": "p", "min_cash": 10}})), 1)


class TestBandeauSurveille(unittest.TestCase):
    def test_alerte_d_un_compte_surveille(self):
        from types import SimpleNamespace
        from radar.__main__ import bet_message, move_message
        wl = {W: {"name": "blubb22", "note": "NVIDIA"}}
        g = SimpleNamespace(payout=10000, cash=1000, pseudonym="blubb22", wallet=W.upper().replace("0X", "0x"), fills=1,
                            first_ts=1000, last_ts=1000, title="T?", outcome="Yes", shares=10000, avg_price=0.1,
                            event_slug="e", slug="s", tx=[])
        text = bet_message(g, 70, ["x"], {}, watchlist=wl)
        self.assertTrue(text.startswith("👁 Compte surveillé : blubb22 (NVIDIA)\n🚨 Pari suspect"))
        self.assertNotIn("👁", bet_message(g, 70, ["x"], {}, watchlist={}))
        drivers = {"wallets": 3, "total": 9000, "top_name": "blubb22", "top_share": 0.6, "top_cash": 5400, "top_wallet": W}
        self.assertTrue(move_message({"question": "Q?"}, -0.2, "Yes", drivers, watchlist=wl).startswith("👁 Compte surveillé"))


if __name__ == "__main__":
    unittest.main()
