import unittest

from radar.scoring import group_buys, is_news_topic, market_move, score_bet


def trade(**kw):
    base = {"side": "BUY", "proxyWallet": "0xabc", "conditionId": "0xc1", "outcome": "Yes",
            "outcomeIndex": 0, "title": "Will Jensen Huang rejoin NVIDIA by December 31, 2026?",
            "slug": "huang", "eventSlug": "huang", "pseudonym": "ljhggk", "timestamp": 1_000}
    base.update(kw)
    return base


class TestScoring(unittest.TestCase):
    def test_cas_huang_declenche_une_alerte(self):
        # 4 achats à 0,065 pour ~4 650 $ depuis un compte de 4 jours, un seul marché
        trades = [trade(size=17_879.45, price=0.065, timestamp=1_000 + i * 1000, transactionHash=f"0x{i}")
                  for i in range(4)]
        [g] = group_buys(trades)
        self.assertEqual(g.fills, 4)
        self.assertAlmostEqual(g.cash, 4648.66, places=0)
        wallet = {"age_days": 4, "markets_traded": 1, "volume_by_market": {"0xc1": 4648}, "busy": False}
        score, why = score_bet(g, wallet, {"volume24hr": 9000})
        self.assertGreaterEqual(score, 80, why)

    def test_baleine_diversifiee_ne_declenche_pas(self):
        [g] = group_buys([trade(size=100_000, price=0.08, title="Will the Fed cut rates in December?")])
        wallet = {"age_days": None, "markets_traded": 420, "volume_by_market": {}, "busy": True}
        score, _ = score_bet(g, wallet, {"volume24hr": 3_000_000})
        self.assertLess(score, 60)

    def test_les_ventes_sont_ignorees(self):
        self.assertEqual(group_buys([trade(side="SELL", size=1000, price=0.05)]), [])

    def test_filtre_actualite(self):
        self.assertTrue(is_news_topic("Will Jensen Huang rejoin NVIDIA by December 31, 2026?"))
        self.assertFalse(is_news_topic("Bitcoin Up or Down - November 24, 3PM ET"))
        self.assertFalse(is_news_topic("Lakers vs. Celtics"))
        self.assertFalse(is_news_topic("Will FC Porto win on 2026-11-24? AND Will FC Bayern win on 2026-11-24?"))
        self.assertTrue(is_news_topic("Will J.D. Vance win the 2028 Republican presidential nomination?"))
        self.assertFalse(is_news_topic("Exact Score: Galatasaray SK 0 - 0 Aston Villa FC?"))
        self.assertFalse(is_news_topic("Some match", slug="ucl-gal-ast-2026-11-24-exact-score"))
        self.assertFalse(is_news_topic("Will X win?", market={"sportsMarketType": "moneyline"}))
        self.assertTrue(is_news_topic("Will Jensen Huang rejoin NVIDIA?", slug="jensen-huang-rejoin-nvidia-by-december-31"))
        self.assertTrue(is_news_topic("Fed decision in December?", slug="fed-decision-in-december"))
        self.assertTrue(is_news_topic("Will Trump meet Xi in 2026?", slug="will-trump-meet-xi-in-2026"))
        self.assertFalse(is_news_topic("Will Bitcoin reach $150,000 in December?"))
        self.assertFalse(is_news_topic("Fed decision in December?", {"sports"}))

    def test_mouvement_de_marche(self):
        m = {"oneHourPriceChange": 0.25, "volume24hr": 150_000, "outcomes": '["Yes", "No"]'}
        self.assertEqual(market_move(m), (0.25, "Yes"))
        self.assertIsNone(market_move({"oneHourPriceChange": 0.12, "volume24hr": 150_000}))
        self.assertIsNone(market_move({"oneHourPriceChange": 0.29, "volume24hr": 26_948}))  # la dinde

    def test_marche_du_jour(self):
        from radar.scoring import is_same_day_market
        now = 1795550000  # 24/11/2026
        self.assertTrue(is_same_day_market({"question": "Will a turkey audibly gobble during the Thanksgiving Turkey Pardon on November 24?"}, now))
        self.assertTrue(is_same_day_market({"question": "X?", "endDate": "2026-11-25T05:00:00Z"}, now))
        self.assertFalse(is_same_day_market({"question": "Will Jensen Huang rejoin NVIDIA by December 31?", "endDate": "2026-12-31T23:59:00Z"}, now))

    def test_auteurs_du_mouvement(self):
        from radar.scoring import move_drivers
        trades = [{"proxyWallet": "0xa", "side": "BUY", "outcomeIndex": 0, "size": 10_000, "price": 0.5, "pseudonym": "whale"},
                  {"proxyWallet": "0xb", "side": "BUY", "outcomeIndex": 0, "size": 1_000, "price": 0.5},
                  {"proxyWallet": "0xc", "side": "SELL", "outcomeIndex": 1, "size": 1_000, "price": 0.5},
                  {"proxyWallet": "0xd", "side": "BUY", "outcomeIndex": 1, "size": 9_999, "price": 0.5}]
        d = move_drivers(trades, 0.25)
        self.assertEqual(d["wallets"], 3)
        self.assertEqual(d["top_name"], "whale")
        self.assertAlmostEqual(d["top_share"], 5000 / 6000)


if __name__ == "__main__":
    unittest.main()


class TestSujets(unittest.TestCase):
    def test_cas_maduro_un_seul_sujet(self):
        from radar.scoring import theme_clusters, theme_keys
        titles = {
            "m1": ("Maduro out by January 31, 2026?", {"politics", "venezuela", "maduro"}),
            "m2": ("Will the U.S. invade Venezuela by January 31, 2026?", {"politics", "venezuela"}),
            "m3": ("Trump invokes War Powers against Venezuela by January 31, 2026?", {"geopolitics"}),
            "m4": ("US forces in Venezuela by January 31, 2026?", set()),
            "x": ("Fed decision in January?", {"economy", "fed"}),
        }
        clusters = theme_clusters({m: theme_keys(t, tags) for m, (t, tags) in titles.items()})
        self.assertEqual(len({clusters[m] for m in ("m1", "m2", "m3", "m4")}), 1)
        self.assertNotEqual(clusters["x"], clusters["m1"])

    def test_trump_seul_ne_relie_pas(self):
        from radar.scoring import theme_clusters, theme_keys
        c = theme_clusters({"a": theme_keys("Will Trump pardon Ghislaine Maxwell?"),
                            "b": theme_keys("Will Trump visit China in 2026?")})
        self.assertNotEqual(c["a"], c["b"])

    def test_score_maduro_30_decembre(self):
        # 30/12 : ~1 323 $ à 0,09 sur « Maduro out », compte de 3-4 jours, 2 marchés Venezuela tradés
        trades = [trade(conditionId="m1", title="Maduro out by January 31, 2026?", size=13_769, price=0.09),
                  trade(conditionId="m1", title="Maduro out by January 31, 2026?", size=850, price=0.10)]
        [g] = group_buys(trades)
        wallet = {"age_days": 3.5, "markets_traded": 2, "busy": False,
                  "volume_by_market": {"m1": 1323, "m4": 96}, "theme_of": {"m1": 0, "m4": 0}}
        score, why = score_bet(g, wallet, None)
        self.assertGreaterEqual(score, 60, why)
        self.assertIn("100% de son argent sur ce sujet (2 marchés tradés)", why)

    def test_paris_leurres_ne_diluent_pas(self):
        # whopperlover : 10 k$ sur l'Iran + quelques petits paris sur 5 autres sujets
        [g] = group_buys([trade(conditionId="iran", title="US strikes Iran by February 28, 2026?", size=80_000, price=0.13)])
        vol = {"iran": 10_400, "groenland": 200, "taiwan": 150, "nobel": 100, "fed": 120, "oscars": 90}
        wallet = {"age_days": 0.5, "markets_traded": 6, "busy": False, "volume_by_market": vol,
                  "theme_of": {c: i for i, c in enumerate(vol)}}
        score, why = score_bet(g, wallet, None)
        self.assertGreaterEqual(score, 60, why)

    def test_mises_reparties_sur_plusieurs_echeances(self):
        from radar.scoring import fmt_usd, theme_burst
        gs = group_buys([trade(conditionId=c, title=f"US strikes Iran by {d}?", size=30_000, price=0.12)
                         for c, d in (("f20", "February 20"), ("f28", "February 28"), ("m15", "March 15"))])
        theme_of = {"f20": 0, "f28": 0, "m15": 0, "autre": 1}
        self.assertAlmostEqual(theme_burst(gs[0], gs, theme_of), 10_800)
        wallet = {"age_days": 1.5, "markets_traded": 3, "busy": False,
                  "volume_by_market": {"f20": 3600, "f28": 3600, "m15": 3600}, "theme_of": theme_of}
        seul, _ = score_bet(gs[0], wallet, None)
        cumul, why = score_bet(gs[0], wallet, None, theme_burst(gs[0], gs, theme_of))
        self.assertGreater(cumul, seul)
        self.assertIn(f"{fmt_usd(10_800)} misés sur ce sujet en 1 h", why)

    def test_marche_deja_joue_ignore(self):
        from radar.scoring import is_longshot
        self.assertFalse(is_longshot(0.001))  # « Non » à 0,1 % sur un marché à 99,9 % : loterie
        self.assertTrue(is_longshot(0.01))
        self.assertTrue(is_longshot(0.065))   # Huang
        self.assertFalse(is_longshot(0.5))

    def test_cote_deja_montee(self):
        from radar.scoring import price_context, runup_points
        h = [(0, 0.045), (3600 * 12, 0.09), (3600 * 24, 0.16)]  # Rubio : 4,5 % → 16 % en 24 h
        ctx = price_context(h, 3600 * 24 + 600)
        self.assertEqual(runup_points(ctx)[0], -15)
        self.assertEqual(runup_points(price_context([(0, 0.06), (86400, 0.062)], 86400 + 60))[0], 5)
        self.assertEqual(runup_points(price_context([(86400, 0.06)], 86400 + 60))[0], 0)  # pas d'historique 24 h

    def test_cote_effondree_juste_avant(self):
        from radar.scoring import price_context, runup_points
        h = [(0, 0.625), (86400, 0.68)]  # Su Chiao-hui : 68 % au dernier relevé, achetée 3,8 % en plein dépouillement
        pts, why = runup_points(price_context(h, 86400 + 1800, paid=0.038), counting=True)
        self.assertEqual(pts, -40)
        self.assertIn("dépouillement", why)
        self.assertEqual(runup_points(price_context([(86400, 0.68)], 86400 + 60, paid=0.038), counting=True)[0], -40)
        # hors dépouillement (grâce de Jim Biden, 22,5 % → 6,6 %) : pas de malus, mais pas de bonus « stable » non plus
        pts, why = runup_points(price_context([(0, 0.20), (86400, 0.225)], 86400 + 60, paid=0.066))
        self.assertEqual(pts, 0)
        self.assertIn("effondrée juste avant", why)
        self.assertEqual(runup_points(price_context([(0, 0.095), (86400, 0.075)], 86400 + 60, paid=0.10))[0], 5)  # initié qui pousse la cote

    def test_favori_brade(self):
        # 02/01/27 : « No » Liban / accord de La Mecque à 92 %, payé 11,9 % dans un trou du carnet
        from radar.__main__ import bet_message
        from radar.scoring import BuyGroup, price_context, score_bet
        g = BuyGroup("0xw", "0xc", "No", 1, "Will Lebanon join the Mecca Agreement by December 31, 2027?", "s", "", "",
                     cash=11_540, shares=96_784, fills=3, first_ts=86400 + 60, last_ts=86400 + 180)
        wallet = {"age_days": 0.3, "markets_traded": 1, "busy": False, "volume_by_market": {"0xc": 11_540}}
        pc = price_context([(0, 0.92), (86400, 0.92)], g.first_ts, paid=g.avg_price)
        def rate(after):
            ctx = {"price": {**pc, "after": after}}
            score, why = score_bet(g, wallet, None, None, ctx)
            return score, " ".join(why), bet_message(g, score, why, {}, context=ctx, watchlist={})
        from radar.scoring import too_early
        t = g.last_ts
        self.assertTrue(too_early({**pc, "after": 0.165}, t, t + 13 * 60))   # pas encore remonté : on attend
        self.assertFalse(too_early({**pc, "after": 0.66}, t, t + 20 * 60))   # remonté : tranché
        self.assertFalse(too_early({**pc, "after": 0.13}, t, t + 28 * 60))   # toujours bas : vraie chute, on alerte
        self.assertFalse(too_early({**pc, "before": 0.12}, t, t + 60))       # issue déjà improbable : pas d'attente
        from radar.__main__ import waiting_lookback
        self.assertEqual(waiting_lookback({}, t, 60), 60)
        attente = {"wait:bet:x": {"ts": t, "first_ts": t}, "bet:y": {"ts": t, "cash": 1}}
        self.assertEqual(waiting_lookback(attente, t + 119 * 60, 60), 121)   # scan en retard de 2 h : on relit jusque-là
        self.assertEqual(waiting_lookback(attente, t + 5 * 3600, 60), 60)    # trop vieux : abandonné
        brade, chute, inconnu = rate(0.90), rate(0.13), rate(None)
        self.assertNotIn("improbable", brade[1])
        self.assertIn("Favori bradé", brade[2])
        self.assertEqual(chute[0] - brade[0], 24)      # vraie nouvelle : la cote reste basse, la note ne change pas
        self.assertIn("improbable", chute[1])
        self.assertIn("Cote effondrée", chute[2])
        self.assertEqual(inconnu[0], chute[0])
        self.assertIn("Cote effondrée", inconnu[2])

    def test_election_premier_ministre(self):
        from radar.scoring import is_election
        self.assertTrue(is_election("Will Benjamin Netanyahu be the next Prime Minister of Israel?"))
        self.assertTrue(is_election("Will Friedrich Merz be the next Chancellor of Germany?"))
        self.assertFalse(is_election("Will Kevin Warsh be the next Fed chair?"))
        self.assertFalse(is_election("Netanyahu out as Prime Minister by December 31?"))

    def test_pari_contre_le_depouillement(self):
        # 28/11/26 : « No » sur Lee Shu-chuan à 3,7 % pendant le dépouillement (67,5 % au dernier relevé) — était à 90
        from radar.scoring import BuyGroup, price_context, score_bet
        g = BuyGroup("0xw", "0xc", "No", 1, "Will Lee Shu-chuan win the next New Taipei Mayor election?", "s",
                     "new-taipei-mayor-election-winner", "", cash=1503, shares=40605, fills=7, first_ts=86400 + 1860, last_ts=86400 + 1860)
        market = {"endDate": "1970-01-02T12:00:00Z", "volume24hr": 1_000_000}
        wallet = {"age_days": 0.6, "markets_traded": 12, "volume_by_market": {"0xc": 12428}}
        ctx = {"price": price_context([(0, 0.61), (86400, 0.675)], g.first_ts, paid=g.avg_price)}
        self.assertLess(score_bet(g, wallet, market, theme_cash=12428, context=ctx)[0], 60)
        far = dict(market, endDate="1970-03-01T00:00:00Z")  # même chute loin du vote : pas de malus dépouillement
        self.assertGreaterEqual(score_bet(g, wallet, far, theme_cash=12428, context=ctx)[0], 60)

    def test_autres_comptes_sur_la_meme_issue(self):
        from radar.scoring import crowd_points, crowd_wallets
        [g] = group_buys([trade(size=20_000, price=0.1)])
        others = [trade(proxyWallet="0xb", size=8_000, price=0.1), trade(proxyWallet="0xc", size=1_000, price=0.1),
                  trade(proxyWallet="0xd", size=9_000, price=0.1, outcomeIndex=1),
                  trade(proxyWallet="0xe", size=9_000, price=0.1, side="SELL")]
        self.assertEqual([w for w, _ in crowd_wallets(others + [trade(size=1, price=0.1)], g)], ["0xb"])
        self.assertEqual(crowd_points(2)[0], 0)  # affiché sans points (non discriminant sur les 20 affaires)
        self.assertEqual(crowd_points(0)[0], 0)

    def test_courbe_continue_de_probabilite(self):
        from radar.scoring import _longshot_pts
        self.assertEqual([_longshot_pts(p) for p in (0.03, 0.05, 0.30, 0.40, 0.6)], [30, 30, 9, 0, 0])


class TestApiV2(unittest.TestCase):
    def test_normalisation_trade_v2(self):
        from radar.polymarket import _rows, normalize_trade
        res = {"data": [{"proxy_wallet": "0xw", "side": "BUY", "token_id": "1", "condition_id": "0xc",
                         "size": 100, "price": 0.07, "timestamp": 1791473091, "outcome": "Yes",
                         "outcome_index": 0, "transaction_hash": "0xt"}],
               "pagination": {"has_more": True, "next_cursor": "abc"}}
        rows, cursor = _rows(res)
        self.assertEqual(cursor, "abc")
        t = normalize_trade(rows[0])
        self.assertEqual((t["proxyWallet"], t["conditionId"], t["outcomeIndex"], t["transactionHash"]),
                         ("0xw", "0xc", 0, "0xt"))
        self.assertEqual(normalize_trade({"timestamp": 1791473091000})["timestamp"], 1791473091)
