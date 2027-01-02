import unittest

from radar import rebuy

T0 = 1_798_000_000
DAY = 86400


def buy(ts, cash, price=0.08, side="BUY", outcome="Yes", cid="0xc"):
    return {"type": "TRADE", "side": side, "outcome": outcome, "condition_id": cid, "timestamp": ts,
            "usdc_size": cash, "size": cash / price}


def cand(**kw):
    return {"key": "bet:0xw:0xc:0", "ts": T0 + 600, "first_ts": T0, "last_ts": T0, "score": 50, "age_days": 4,
            "markets_traded": 2, "busy": False, "wallet": "0xw", "condition_id": "0xc", "outcome": "Yes",
            "title": "Maduro out by January 31?", "event_slug": "maduro-out", "name": "Burdensome", **kw}


class TestRemise(unittest.TestCase):
    def setUp(self):
        self.seen, self.acts = {}, [buy(T0, 1323)]
        self.market = {"closed": False, "endDate": "2027-01-15T00:00:00Z"}

    def scan(self, now, alerted=frozenset(), cands=None, fetch=None):
        return rebuy.check(self.seen, now, cands or [cand()], alerted, fetch or (lambda w: (self.acts, None)),
                           lambda c: self.market)

    def test_remises_sur_plusieurs_jours(self):
        self.assertEqual(self.scan(T0 + 900), [])
        self.acts.append(buy(T0 + DAY, 5000))
        out = self.scan(T0 + DAY + 600)
        self.assertEqual(len(out), 1)
        self.assertIn("2e mise en 2 jours", out[0][1])
        self.assertEqual(self.scan(T0 + DAY + 1500), [])           # déjà dit
        self.acts.append(buy(T0 + 2 * DAY, 4000))
        self.assertEqual(self.scan(T0 + 2 * DAY + 600), [])        # pas encore doublé depuis le dernier message
        self.acts.append(buy(T0 + 2 * DAY + 7200, 3000))
        self.assertIn("4e mise en 3 jours", self.scan(T0 + 2 * DAY + 9000)[0][1])  # les petites remises s'additionnent

    def test_pas_de_message(self):
        for extra in ([buy(T0 + DAY, 400)],                                     # trop petit
                      [buy(T0 + 1200, 5000)],                                   # même mise qui continue
                      [buy(T0 + DAY, 5000), buy(T0 + DAY + 60, 2000, side="SELL")],
                      [buy(T0 + DAY, 5000), buy(T0 + DAY + 60, 2000, outcome="No")],
                      [buy(T0 + DAY, 5000, price=0.8)],                         # plus improbable du tout
                      [buy(T0 + DAY, 5000, cid="0xautre")]):
            self.setUp()
            self.scan(T0 + 900)
            self.acts += extra
            self.assertEqual(self.scan(T0 + DAY + 600), [], extra)

    def test_marche_clos_ou_lointain(self):
        for market in ({"closed": True}, {"closed": False, "endDate": "2028-01-01T00:00:00Z"}, None):
            self.setUp()
            self.market = market
            self.scan(T0 + 900)
            self.acts.append(buy(T0 + DAY, 5000))
            self.assertEqual(self.scan(T0 + DAY + 600), [])

    def test_mise_en_service_sans_rafale(self):
        self.acts.append(buy(T0 + DAY, 5000))
        self.assertEqual(self.scan(T0 + 5 * DAY), [])              # remise ancienne : on part de maintenant
        self.acts.append(buy(T0 + 6 * DAY, 7000))
        self.assertEqual(len(self.scan(T0 + 6 * DAY + 600)), 1)

    def test_pas_de_doublon_avec_pari_suspect(self):
        self.scan(T0 + 900)
        self.acts.append(buy(T0 + DAY, 5000))
        self.assertEqual(self.scan(T0 + DAY + 600, {"bet:0xw:0xc:0"}), [])
        self.assertEqual(self.scan(T0 + DAY + 1500), [])

    def test_panne_api(self):
        self.scan(T0 + 900)
        self.acts.append(buy(T0 + DAY, 5000))

        def ko(w):
            raise OSError("down")
        self.assertEqual(self.scan(T0 + DAY + 600, fetch=ko), [])
        self.assertEqual(len(self.scan(T0 + DAY + 1500)), 1)       # rien de perdu

    def test_profil(self):
        now = T0 + 1000
        self.assertEqual(len(rebuy.tracked([cand()], now)), 1)
        for bad in ({"score": 44}, {"age_days": 31}, {"age_days": None}, {"markets_traded": 6}, {"busy": True},
                    {"ts": now - 31 * DAY}):
            self.assertEqual(rebuy.tracked([cand(**bad)], now), {}, bad)


if __name__ == "__main__":
    unittest.main()
