import unittest

from radar import pricewatch as pw

CFG = [{"slug": "var-dec31", "outcome": "Yes", "rise": 0.03, "label": "Variational d'ici le 31/12", "why": "position « Non »"}]


def mk(yes, bid=None, ask=None, closed=False):
    return {"slug": "var-dec31", "outcomes": '["Yes", "No"]', "outcomePrices": f'["{yes}", "{1 - yes}"]',
            "bestBid": bid, "bestAsk": ask, "closed": closed}


def run(seen, now, m):
    return pw.check(seen, now, lambda s: m, CFG)


class TestAlerteDeCote(unittest.TestCase):
    def test_premier_passage_silencieux_puis_montee(self):
        seen = {}
        self.assertEqual(run(seen, 1, mk(0.70)), [])
        self.assertEqual(run(seen, 2, mk(0.72)), [])  # +2 pts : sous le seuil
        [(key, text)] = run(seen, 3, mk(0.735))
        self.assertIn("70.0% → <b>73.5%</b> (+3.5 pts)", text)
        self.assertIn("Variational d'ici le 31/12", text)
        self.assertEqual(run(seen, 4, mk(0.75)), [])  # la référence repart de 73,5 %

    def test_reference_suit_les_baisses(self):
        seen = {}
        run(seen, 1, mk(0.70))
        run(seen, 2, mk(0.60))
        [(_, text)] = run(seen, 3, mk(0.64))
        self.assertIn("60.0% → <b>64.0%</b>", text)

    def test_milieu_de_fourchette_et_issue_non(self):
        self.assertAlmostEqual(pw.price(mk(0.7065, 0.70, 0.712), "Yes"), 0.706)
        self.assertAlmostEqual(pw.price(mk(0.7065, 0.70, 0.712), "No"), 0.294)
        self.assertAlmostEqual(pw.price(mk(0.30, 0.10, 0.50), "Yes"), 0.30)  # fourchette trop large : prix affiché

    def test_panne_et_marche_ferme(self):
        seen = {}
        run(seen, 1, mk(0.70))

        def boom(slug):
            raise OSError("geo")
        self.assertEqual(pw.check(seen, 2, boom, CFG), [])
        self.assertEqual(seen["price:var-dec31"]["ts"], 2)
        self.assertEqual(run(seen, 3, mk(1.0, closed=True)), [])
        self.assertNotIn("price:var-dec31", seen)


if __name__ == "__main__":
    unittest.main()
