import unittest

from radar import tgcontrol


class TestCommandesTelegram(unittest.TestCase):
    def setUp(self):
        self.st, self.sent, self.calls = {}, [], []

    def switch(self, on):
        self.calls.append(on)
        return (200, {"ok": True, "live": on})

    def run_poll(self, msgs, now=1000, chat="42"):
        ups = [{"update_id": i, "message": m} for i, m in enumerate(msgs, start=self.st.get("tg", {}).get("offset", 1))]
        return tgcontrol.poll(now, self.st, "T", chat, status=lambda: "ETAT", switch=self.switch,
                              send=self.sent.append, get=lambda token, off: [u for u in ups if u["update_id"] >= off])

    def msg(self, text, chat=42, date=1000):
        return {"chat": {"id": chat}, "date": date, "text": text}

    def test_lancer_avec_oui(self):
        self.run_poll([self.msg("/reel_on")])
        self.assertEqual(self.calls, [])
        self.assertIn("OUI", self.sent[-1])
        self.run_poll([self.msg("OUI", date=1050)], now=1050)
        self.assertEqual(self.calls, [True])
        self.assertIn("ACTIVÉ", self.sent[-1])

    def test_oui_trop_tard_ou_sans_demande(self):
        self.run_poll([self.msg("OUI")])
        self.assertEqual(self.calls, [])
        self.run_poll([self.msg("/reel_on")])
        self.run_poll([self.msg("OUI", date=1200)], now=1200)  # > 2 min
        self.assertEqual(self.calls, [])
        self.run_poll([self.msg("oui", date=1010)], now=1010)  # minuscules : ignoré
        self.assertEqual(self.calls, [])

    def test_couper_et_etat(self):
        self.run_poll([self.msg("/reel_off"), self.msg("/etat@MonBot")])
        self.assertEqual(self.calls, [False])
        self.assertEqual(self.sent[-1], "ETAT")

    def test_autre_conversation_et_vieux_messages_ignores(self):
        self.run_poll([self.msg("/reel_on", chat=666), self.msg("OUI", chat=666)])
        self.run_poll([self.msg("/reel_off", date=100)])  # vieux de 15 min
        self.assertEqual((self.calls, self.sent), ([], []))
        self.assertEqual(self.st["tg"]["offset"], 4)  # lus quand même, jamais rejoués

    def test_aide(self):
        self.run_poll([self.msg("/aide"), self.msg("/inconnue")])
        self.assertIn("/reel_on", self.sent[0])
        self.assertIn("20 $", self.sent[0])
        self.assertIn("/aide", self.sent[1])

    def test_rien_de_neuf(self):
        self.assertFalse(self.run_poll([]))


if __name__ == "__main__":
    unittest.main()


class TestMiseAJour(unittest.TestCase):
    def test_maj_lance_la_mise_a_jour(self):
        from radar import tgcontrol as tg
        calls = []
        rep = tg.handle("/maj", 1000, {}, status=lambda: "", switch=lambda on: (200, {"ok": True}),
                        update=lambda: calls.append(1) or (200, {"ok": True, "started": True}))
        self.assertEqual(calls, [1])
        self.assertIn("Mise à jour lancée", rep)
        self.assertIn("indisponible", tg.handle("/maj", 1000, {}, status=lambda: "", switch=lambda on: (200, {})))

    def test_resultat_envoye_une_fois(self):
        from radar import tgcontrol as tg
        self.assertIn("à jour", tg.report_update({"notify": True, "ok": True, "version": "abc · x"}))
        self.assertIn("ratée", tg.report_update({"notify": True, "ok": False, "error": "tests en échec"}))
        self.assertIsNone(tg.report_update({"notify": True, "ok": True, "notified": True}))
        self.assertIsNone(tg.report_update({"notify": False, "ok": True}))


class TestAchatVariational(unittest.TestCase):
    def test_interrupteur_separe(self):
        from radar import tgcontrol as tg
        copy, snipe, state = [], [], {}
        kw = dict(status=lambda: "", switch=lambda on: copy.append(on) or (200, {"ok": True}),
                  snipe_switch=lambda on: snipe.append(on) or (200, {"ok": True}))
        self.assertIn("Aucune activation", tg.handle("ACHAT", 1000, state, **kw))  # pas de /achat_on avant
        self.assertIn("ACHAT", tg.handle("/achat_on", 1000, state, **kw))
        self.assertIn("Aucun lancement", tg.handle("OUI", 1010, state, **kw))  # OUI ne lance pas l'achat
        self.assertIn("ACTIVÉ", tg.handle("ACHAT", 1010, state, **kw))
        self.assertEqual((copy, snipe), ([], [True]))  # la copie à 1 $ n'est pas touchée
        self.assertIn("COUPÉ", tg.handle("/achat_off", 1020, state, **kw))
        self.assertEqual(snipe, [True, False])
        tg.handle("/achat_on", 2000, state, **kw)
        self.assertIn("Aucune activation", tg.handle("ACHAT", 2000 + tg.CONFIRM_WINDOW + 1, state, **kw))  # trop tard
        self.assertEqual(snipe, [True, False])


class TestTableau(unittest.TestCase):
    def test_commande(self):
        from radar import tgcontrol as tg
        kw = dict(status=lambda: "", switch=lambda on: (200, {"ok": True}))
        self.assertIn("2 fichiers", tg.handle("/tableau", 1000, {}, tableau=lambda: 2, **kw))
        self.assertIn("pas encore", tg.handle("/tableau", 1000, {}, tableau=lambda: 0, **kw))
        self.assertIn("indisponible", tg.handle("/tableau", 1000, {}, **kw))
        self.assertIn("tableau", [c for c, _ in tg.COMMANDS])
        self.assertIn("/tableau", tg.AIDE)

    def test_photo_sans_jeton_ni_bouton(self):
        import tempfile
        from pathlib import Path
        from radar import copytrade as ct, dashboard
        st = ct.load_state(Path("/nonexistent/x.json"))
        with tempfile.TemporaryDirectory() as d:
            ct.write_dashboard(st, 1797760000, False, {}, Path(d))
            tok = (Path(d) / "ui_token").read_text().strip()
            self.assertIn(tok, (Path(d) / "tableau-reel.html").read_text())
            sent = []
            n = ct.send_tableau(Path(d), send=lambda name, data, cap: sent.append((name, data.decode())) or True)
        self.assertEqual(n, 2)
        self.assertEqual([s[0] for s in sent], ["tableau-simulation.html", "tableau-reel.html"])
        for name, page in sent:
            self.assertNotIn(tok, page)
            self.assertIn('"offline": true', page)
            self.assertNotIn('http-equiv="refresh"', page)
