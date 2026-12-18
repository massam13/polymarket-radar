import unittest
from pathlib import Path

from radar import scout

NOW = 1_800_000_000


def fake_get(acts, positions, board=()):
    def get(base, path, params=None):
        if path == "/v2/activity":
            return {"data": acts}
        if path == "/v2/positions":
            return {"data": positions.get(params.get("status"), [])}
        if path == "/v2/leaderboard":
            return {"data": list(board)}
        return {"data": []}
    return get


class TestRepérage(unittest.TestCase):
    def acts(self, n=40, size=50, price=0.5, days=20):
        return [{"type": "TRADE", "side": "BUY", "usdc_size": size, "price": price, "timestamp": NOW - (i % days) * 86400 - 60,
                 "title": "Will X win - Game 1?"} for i in range(n)]

    def test_fiche(self):
        pos = {"CLOSED": [{"token_id": str(i), "realized_pnl": 5, "total_size": 20, "avg_price": 0.5} for i in range(15)],
               "REDEEMABLE_LOST": [{"token_id": f"l{i}", "realized_pnl": -10, "total_size": 20, "avg_price": 0.5} for i in range(5)]}
        c = scout.card("0xAB", NOW, fake_get(self.acts(), pos))
        self.assertEqual((c["trades"], c["resolved"], c["wins"], c["days"], c["markets"]), (40, 20, 15, 20, 1))
        self.assertEqual((c["avg"], c["med"], c["pnl"], c["mid"]), (50.0, 50.0, 25.0, 1.0))
        self.assertEqual(c["topics"], ["Will X win"])
        self.assertEqual((c["staked"], c["roi"]), (200.0, 0.125))  # 15 × +50 % et 5 × −100 %, 1 $ sur chacun
        self.assertEqual((c["copy_n"], c["copy_wins"], c["copy_roi"]), (20, 15, 0.125))
        self.assertTrue(scout.fits(c, NOW))

    def test_rentabilite_copiable(self):
        """Seules les positions achetées entre 20 et 70 % comptent : le gros gain à 10 % n'est pas copiable."""
        pos = {"CLOSED": [{"token_id": "a", "realized_pnl": 900, "total_size": 1000, "avg_price": 0.1},
                          {"token_id": "b", "realized_pnl": 10, "total_size": 100, "avg_price": 0.5},
                          {"token_id": "c", "realized_pnl": -20, "total_size": 100, "avg_price": 0.4}]}
        c = scout.card("0xAB", NOW, fake_get(self.acts(), pos))
        self.assertEqual((c["copy_n"], c["copy_wins"], c["copy_roi"]), (2, 1, -0.15))  # (+20 % − 50 %) / 2, 1 $ sur chacun
        self.assertEqual(c["roi"], round((9 + 0.2 - 0.5) / 3, 4))
        ordre = sorted([{"copy_roi": None, "pnl": 9}, {"copy_roi": 0.1, "pnl": 1}, {"copy_roi": 0.3, "pnl": 1}], key=scout.rank)
        self.assertEqual([o["copy_roi"] for o in ordre], [0.3, 0.1, None])

    def test_profil_ecarte(self):
        base = {"resolved": 30, "wins": 24, "days": 20, "pnl": 100, "med": 50, "mid": 0.6, "last": NOW - 3600}
        self.assertTrue(scout.fits(base, NOW))
        for k, v in {"med": 5000, "wins": 15, "pnl": -1, "last": NOW - 5 * 86400, "mid": 0.1, "resolved": 5}.items():
            self.assertFalse(scout.fits({**base, k: v}, NOW), k)

    def test_scan_garde_les_suivis_a_part(self):
        pos = {"CLOSED": [{"token_id": str(i), "realized_pnl": 5} for i in range(25)]}
        get = fake_get(self.acts(), pos, board=[{"user_id": "0x" + "1" * 40, "user_name": "Bob"}])
        res = scout.scan({"0x" + "2" * 40: "Moi"}, NOW, get, workers=1)
        self.assertEqual(list(res["followed"]), ["0x" + "2" * 40])
        self.assertEqual([c["name"] for c in res["candidates"]], ["Bob"])


if __name__ == "__main__":
    unittest.main()


class TestPageValide(unittest.TestCase):
    def test_script_des_pages(self):
        """Le JavaScript des deux tableaux doit être valide (vérifié avec node s'il est installé)."""
        import shutil, subprocess, tempfile
        from radar import copytrade as ct, dashboard
        node = shutil.which("node")
        if not node:
            self.skipTest("node absent")
        st = ct.load_state(Path(tempfile.mkdtemp()) / "x.json")
        card = {"wallet": "0x" + "1" * 40, "name": "Bob", "trades": 3, "buys": 3, "days": 2, "avg": 5, "med": 5, "mid": 1,
                "resolved": 2, "wins": 1, "pnl": 3, "last": NOW, "topics": ["A"]}
        sc = {"ts": NOW, "days": 30, "scanned": 1, "rules": scout.RULES, "followed": {}, "candidates": [card]}
        for book in ("sim", "live"):
            h = dashboard.render(st, NOW, book=book, settings={"leaders": ct.LEADERS, "stake": 1, "max_day": 20, "min_cash": 10,
                                 "min_price": .2, "max_price": .7, "slippage": .03, "max_lag": 90, "poll": 5}, scouting=sc)
            a = h.index("<script>") + 8
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
                f.write(h[a:h.index("</script>", a)])
            r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-500:])
