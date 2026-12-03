import json
import unittest

from radar import traps

KIM_RULE = ('If Supreme Leader of North Korea Kim Jong Un visits China between market creation and the specified date, '
            '11:59 PM ET, this market will resolve to "Yes". Otherwise, this market will resolve to "No".')


def market(q="Kim Jong Un visits China by December 31, 2026?", desc=KIM_RULE, yes=0.5, created="2026-12-01T00:59:36Z",
           cid="0xkim"):
    return {"question": q, "description": desc, "conditionId": cid, "createdAt": created, "volume": "1000",
            "outcomes": json.dumps(["Yes", "No"]), "outcomePrices": json.dumps([str(yes), str(1 - yes)]),
            "events": [{"slug": "kim-jong-un-visits-china-by"}]}


CREATED = traps._ts("2026-12-01T00:59:36Z")


class TestPieges(unittest.TestCase):
    def test_clause_reconnue(self):
        self.assertIn("between market creation", traps.clause(KIM_RULE))
        self.assertIn("prior to this market", traps.clause("Announcements made prior to this market's creation will not count."))
        self.assertIsNone(traps.clause("This market resolves Yes if Kim visits China by December 31."))

    def test_cas_kim_jong_un(self):
        seen = {}
        # 1er passage après la création : « Oui » déjà à 97 % → alerte « le public croit l'affaire faite » directement
        [(key, text)] = traps.check(seen, CREATED + 600, lambda since: [market(yes=0.97)], lambda cid: None)
        self.assertEqual(key, "trapmsg:0xkim:high")
        self.assertIn("97.0%", text)
        self.assertIn("between market creation", text)
        # passage suivant : rien de nouveau
        self.assertEqual(traps.check(seen, CREATED + 1500, lambda since: [market(yes=0.97)], lambda cid: market(yes=0.99)), [])

    def test_marches_de_cours_ignores(self):
        rule = ("This market will resolve to \"Yes\" if, at any point after market creation and during December 2026, "
                "any 1-minute candle for NVIDIA (NVDA) has a High at or above $152. Price action before this market's "
                "creation will not be considered.")
        nvda = market(q="Will NVIDIA (NVDA) hit (HIGH) $152 in December?", desc=rule, yes=0.9995, cid="0xnvda")
        hype = market(q="Will Hyperliquid dip to $64 in December?", desc=KIM_RULE.replace("Kim Jong Un visits China",
                      "Hyperliquid trades at $64"), yes=0.99, cid="0xhype")
        seen = {}
        self.assertEqual(traps.check(seen, CREATED + 600, lambda since: [nvda, hype], lambda cid: None), [])
        self.assertNotIn("trap:0xnvda", seen)
        # déjà suivi avant le correctif : plus d'alerte non plus
        seen["trap:0xnvda"] = {"ts": CREATED, "created": CREATED, "rule": rule, "high": False}
        self.assertEqual(traps.check(seen, CREATED + 1500, lambda since: [], lambda cid: nvda), [])

    def test_alerte_quand_le_oui_s_envole(self):
        seen = {}
        self.assertEqual(traps.check(seen, CREATED + 600, lambda since: [market(yes=0.30)], lambda cid: None), [])
        self.assertIn("trap:0xkim", seen)  # suivi en silence tant que « Oui » reste bas
        self.assertEqual(traps.check(seen, CREATED + 1500, lambda since: [], lambda cid: market(yes=0.60)), [])
        [(key, text)] = traps.check(seen, CREATED + 2400, lambda since: [], lambda cid: market(yes=0.92))
        self.assertEqual(key, "trapmsg:0xkim:high")
        self.assertIn("92.0%", text)
        # au-delà de 48 h, on ne suit plus
        seen2 = {"trap:0xkim": {"ts": 0, "created": CREATED, "rule": "r", "high": False}}
        self.assertEqual(traps.check(seen2, CREATED + 49 * 3600, lambda since: [], lambda cid: market(yes=0.95)), [])

    def test_hors_actualite_et_sans_clause_ignores(self):
        seen = {}
        sport = market(q="Lakers vs. Celtics", cid="0xs")
        plain = market(desc="Resolves Yes if Kim visits China by December 31.", cid="0xp")
        self.assertEqual(traps.check(seen, CREATED + 600, lambda since: [sport, plain], lambda cid: None), [])


if __name__ == "__main__":
    unittest.main()
