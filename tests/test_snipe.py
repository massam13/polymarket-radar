import json
import unittest

from radar import snipe

NOW = 1797760000  # 20/12/2026
ROAD_TODO = "* [x] Launch Omni\n* [ ] Launch of the $VAR token\n"
ROAD_DONE = "* [x] Launch Omni\n* [x] Launch of the $VAR token\n"


def tg(*posts):
    return "".join(f'<div class="tgme_widget_message_wrap"><div data-post="variational_io/{i}">'
                   f'<div class="tgme_widget_message_text js-message_text">{t}</div></div></div>' for i, t in posts)


MARKET = [{"outcomes": '["Yes", "No"]', "clobTokenIds": '["TYES", "TNO"]', "closed": False, "acceptingOrders": True}]


class Trader:
    def __init__(self, cash=200.0, error=""):
        self.calls, self.money, self.error = [], cash, error

    def cash(self):
        if self.money is None:
            raise OSError("illisible")
        return self.money

    def order(self, token, side, amount, price, max_amount=1.0):
        self.calls.append((token, side, amount, price, max_amount))
        if self.error:
            return {"success": False, "errorMsg": self.error}
        return {"success": True, "makingAmount": "50", "takingAmount": "62.5"}


class TestAchatVariational(unittest.TestCase):
    def run_once(self, st, road, posts, now, trader=None):
        pages = {snipe.ROADMAP: road, snipe.TELEGRAM: tg(*posts)}
        return snipe.check(now, st, trader=trader, fetch=lambda u: pages[u], get=lambda *a, **k: MARKET)

    def test_phrases(self):
        yes = ["$VAR is now live! Claim your tokens on omni.variational.io", "The Variational token has launched.",
               "VAR token claims are now open", "VAR is now live on Omni. Claim now", "The Variational TGE is live",
               "$VAR is live. Claim your tokens now. Registration remains open until February 27, 2027.",
               "$VAR is now live! More details coming soon.", "The $VAR TGE has officially started.",
               "The wait is over. Claim your $VAR now. Trading is now open.", "$VAR is now live and VAR perps are now live"]
        no = ["$VAR is coming soon", "The $VAR token will launch on January 15", "TGE scheduled for 2027",
              "New market listed: BTC-PERP is now live", "Airdrop registration for $VAR closes on Feb 27",
              "The VAR Airdrop Program Terms and Conditions are now live in the Omni app.",
              "Synopsys`$SNPS` perps are now live with zero fees. Listing ≠ endorsement.", "Our new token dashboard is live",
              "Points will be distributed until $VAR is live.", "Once the VAR token is live, claims are open to everyone.",
              "$VAR is live on January 15.", "The $VAR TGE is live next week", "Is VAR live? Not yet.", "$VAR is live?",
              "VAR points checker is now live. Token coming soon.", "VAR airdrop registration is now open.",
              "Beware: any post saying $VAR is live is a scam.", "$VAR perps are now live with up to 5x leverage.",
              "$VAR is now live on testnet", "The VAR eligibility page is now live"]
        for t in yes:
            self.assertTrue(snipe.announces_launch(t), t)
        for t in no:
            self.assertFalse(snipe.announces_launch(t), t)

    def test_annonce_achete_une_fois(self):
        st, tr = {}, Trader()
        old = (1, "$VAR is now live!")  # déjà là au premier passage : ignorée
        self.assertEqual(self.run_once(st, ROAD_TODO, [old], NOW, tr), [])
        self.assertEqual(self.run_once(st, ROAD_TODO, [old, (2, "The $VAR token will launch on January 15")], NOW + 30, tr), [])
        self.assertEqual(tr.calls, [])
        [msg] = self.run_once(st, ROAD_TODO, [old, (3, "$VAR is now live! Claim now")], NOW + 60, tr)
        self.assertEqual(tr.calls, [("TYES", "BUY", 50.0, 0.92, 50.0)])
        self.assertIn("Acheté", msg)
        self.assertEqual(self.run_once(st, ROAD_DONE, [(4, "$VAR is live")], NOW + 90, tr), [])  # désarmé
        self.assertEqual(len(tr.calls), 1)
        self.assertIn("fait", snipe.status(st))

    def test_feuille_de_route_reel_coupe_puis_active(self):
        st = {}
        self.run_once(st, ROAD_TODO, [], NOW)
        [msg] = self.run_once(st, ROAD_DONE, [], NOW + 30)  # réel coupé : alerte, pas d'achat
        self.assertIn("pas d'achat", msg)
        self.assertEqual(self.run_once(st, ROAD_DONE, [], NOW + 60), [])  # une seule alerte
        tr = Trader()
        [msg] = self.run_once(st, ROAD_DONE, [], NOW + 90, tr)  # Tim active le réel : le bot achète
        self.assertEqual(len(tr.calls), 1)

    def test_mise_ramenee_au_solde(self):
        self.assertEqual([snipe.stake(c) for c in (200, 30, 50.2, None)], [50.0, 29.7, 49.69, 50.0])
        for cash, amount in ((30.0, 29.7), (None, 50.0)):
            st, tr = {}, Trader(cash)
            self.run_once(st, ROAD_TODO, [], NOW, tr)
            self.run_once(st, ROAD_DONE, [], NOW + 30, tr)
            self.assertEqual(tr.calls, [("TYES", "BUY", amount, 0.92, 50.0)])

    def test_solde_insuffisant_reste_arme(self):
        post = (3, "$VAR is now live! Claim now")
        for broke in (Trader(0.4), Trader(30.0, "x not enough balance / allowance")):
            st = {}
            self.run_once(st, ROAD_TODO, [], NOW, broke)
            [msg] = self.run_once(st, ROAD_TODO, [post], NOW + 30, broke)
            self.assertIn("solde insuffisant", msg)
            self.assertEqual(self.run_once(st, ROAD_TODO, [post], NOW + 60, broke), [])  # un seul message
            tr = Trader(80.0)  # compte rechargé : l'annonce déjà vue déclenche quand même
            [msg] = self.run_once(st, ROAD_TODO, [post], NOW + 90, tr)
            self.assertIn("Acheté", msg)
            self.assertEqual(self.run_once(st, ROAD_TODO, [post], NOW + 120, tr), [])
            self.assertEqual(len(tr.calls), 1)

    def test_autre_refus_une_seule_tentative(self):
        st, tr = {}, Trader(80.0, "timeout")
        self.run_once(st, ROAD_TODO, [], NOW, tr)
        self.assertIn("refusé", self.run_once(st, ROAD_DONE, [], NOW + 30, tr)[0])
        self.assertEqual(self.run_once(st, ROAD_DONE, [], NOW + 60, tr), [])
        self.assertEqual(len(tr.calls), 1)

    def test_annonce_telegram_reel_active_apres(self):
        st, tr, post = {}, Trader(), (3, "$VAR is now live! Claim now")
        self.run_once(st, ROAD_TODO, [], NOW)
        self.assertIn("/achat_on", self.run_once(st, ROAD_TODO, [post], NOW + 30)[0])
        self.assertIn("Acheté", self.run_once(st, ROAD_TODO, [post], NOW + 60, tr)[0])

    def test_apres_le_31(self):
        st, tr = {}, Trader()
        self.run_once(st, ROAD_TODO, [], snipe.DEADLINE - 100)
        self.assertEqual(self.run_once(st, ROAD_DONE, [], snipe.DEADLINE + 1, tr), [])
        self.assertEqual(tr.calls, [])

    def test_plafond_du_vrai_ordre(self):
        from radar.copytrade import LiveTrader
        t = LiveTrader.__new__(LiveTrader)
        with self.assertRaises(RuntimeError):
            t.order("T", "BUY", 5.0, 0.5)  # la copie reste plafonnée à 1 $
        with self.assertRaises(RuntimeError):
            t.order("T", "BUY", 80.0, 0.5, max_amount=80.0)  # jamais plus que snipe.MAX_SPEND


if __name__ == "__main__":
    unittest.main()
