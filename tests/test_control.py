import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from radar import control


class TestBouton(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "tableau-reel.html").write_text("<p>reel</p>")
        (self.dir / "tableau-simulation.html").write_text("<p>sim</p>")
        self.live, self.stop = self.dir / "COPY_LIVE", self.dir / "STOP"
        self.ok = (True, "")
        self.calls, self.reply = [], {}
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), control.handler(self.dir, self.live, self.stop, "s3cret",
                                                                         check_ready=lambda: self.ok, run=self.fake_ssh))
        self.port = self.srv.server_address[1]
        self.hosts = control.HOSTS
        control.HOSTS = {f"127.0.0.1:{self.port}"}
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        control.HOSTS = self.hosts
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, origin=True, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Content-Type": "application/json"}
        if origin:
            h["Origin"] = f"http://127.0.0.1:{self.port}"
        if host:
            h["Host"] = host
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        return r.status, r.read()

    def test_page_et_hote(self):
        self.assertEqual(self.req("GET", "/reel"), (200, b"<p>reel</p>"))
        self.assertEqual(self.req("GET", "/reel", host="evil.example:80")[0], 403)  # DNS rebinding

    def test_marche_arret(self):
        self.stop.touch()
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "confirm": "OUI", "token": "s3cret"}, origin=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "confirm": "OUI", "token": "faux"})[0], 403)
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "token": "s3cret"})[0], 400)  # pas de OUI
        self.ok = (False, "clé absente")
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "confirm": "OUI", "token": "s3cret"})[0], 409)
        self.assertFalse(self.live.exists())
        self.ok = (True, "")
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "confirm": "OUI", "token": "s3cret"})[0], 200)
        self.assertTrue(self.live.exists())
        self.assertFalse(self.stop.exists())
        self.assertEqual(self.req("POST", "/api/live", {"on": False, "token": "s3cret"})[0], 200)
        self.assertFalse(self.live.exists())

    def fake_ssh(self, host, cmd):
        self.calls.append((host, cmd))
        r = self.reply.get(cmd)
        if isinstance(r, Exception):
            raise r
        return r

    def test_relie_au_serveur(self):
        (self.dir / "REMOTE").write_text("tim@serveur.local\n")
        self.reply = {"page": b'<html><body><script>{"ui_token": "@@JETON@@"}</script></body></html>',
                      "on": b'{"ok": true, "live": true}', "off": b'{"ok": true, "live": false}'}
        code, body = self.req("GET", "/reel")
        self.assertEqual(code, 200)
        self.assertIn(b'"ui_token": "s3cret"', body)  # jeton local, pas celui du serveur
        self.assertIn(b"Mac serveur", body)
        self.reply["simpage"] = b'{"ok": false, "error": "commande refus\xc3\xa9e"}'  # serveur pas encore à jour
        code, body = self.req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"simulation de CE Mac", body)  # page locale, bandeau rouge
        self.reply["simpage"] = b'<html><body>sim serveur {"ui_token": "@@JETON@@"}</body></html>'
        code, body = self.req("GET", "/")
        self.assertIn(b"sim serveur", body)
        self.assertIn(b"Simulation du Mac serveur", body)
        self.assertIn(b'"ui_token": "s3cret"', body)
        self.calls.clear()
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "token": "s3cret"})[0], 400)  # OUI toujours exigé
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "confirm": "OUI", "token": "s3cret"})[0], 200)
        self.assertFalse(self.live.exists())  # rien en local
        self.assertEqual(self.req("POST", "/api/live", {"on": False, "token": "s3cret"})[0], 200)
        self.assertEqual([c for _, c in self.calls], ["on", "off"])
        self.reply = {"on": b'{"ok": false, "error": "absente"}', "page": RuntimeError("Connection refused")}
        self.assertEqual(self.req("POST", "/api/live", {"on": True, "confirm": "OUI", "token": "s3cret"})[0], 409)
        self.assertEqual(self.req("GET", "/reel")[0], 502)
        self.reply = {"off": RuntimeError("timeout")}
        code, body = self.req("POST", "/api/live", {"on": False, "token": "s3cret"})
        self.assertEqual(code, 502)
        self.assertIn("injoignable", json.loads(body)["error"])

    def test_mise_a_jour(self):
        """Relié : la mise à jour part sur le serveur par SSH. Sans serveur : script local absent = refus clair."""
        self.assertEqual(self.req("POST", "/api/update", {"token": "faux"})[0], 403)
        code, body = self.req("POST", "/api/update", {"token": "s3cret"})
        self.assertEqual(code, 409)
        self.assertIn("absent", json.loads(body)["error"])
        (self.dir / "REMOTE").write_text("tim@serveur.local\n")
        self.reply = {"update": b'{"ok": true, "version": "abc"}'}
        code, body = self.req("POST", "/api/update", {"token": "s3cret"})
        self.assertEqual((code, json.loads(body)["version"]), (200, "abc"))
        self.assertEqual(self.calls[-1][1], "update")

    def test_jeton_prive(self):
        t = control.token(self.dir)
        self.assertEqual(control.token(self.dir), t)
        self.assertEqual((self.dir / "ui_token").stat().st_mode & 0o777, 0o600)


class TestComptesCopies(unittest.TestCase):
    W = "0x" + "ab" * 20

    def test_ajout_retrait(self):
        from radar import follow
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "scout.json").write_text(json.dumps({"candidates": [{"wallet": self.W, "name": "Nouveau"}]}))
            self.assertEqual(control.set_leader(d, self.W, True), (True, ""))
            cur = follow.load(d / "leaders.json")
            self.assertEqual(cur[self.W], "Nouveau")
            self.assertEqual(len(cur), len(follow.DEFAULT) + 1)
            self.assertEqual(control.set_leader(d, self.W, False), (True, ""))
            self.assertNotIn(self.W, follow.load(d / "leaders.json"))
            self.assertFalse(follow.change(d / "leaders.json", "0xpasbon", True)[0])

    def test_api_relie_au_serveur(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "REMOTE").write_text("tim@serveur.local")
            calls = []
            run = lambda host, cmd: calls.append(cmd) or b'{"ok": true}'
            srv = ThreadingHTTPServer(("127.0.0.1", 0), control.handler(d, d / "COPY_LIVE", d / "STOP", "s", run=run))
            port, hosts = srv.server_address[1], control.HOSTS
            control.HOSTS = {f"127.0.0.1:{port}"}
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("POST", "/api/leaders", body=json.dumps({"wallet": self.W, "on": True, "token": "s"}),
                          headers={"Origin": f"http://127.0.0.1:{port}"})
                self.assertEqual(c.getresponse().status, 200)
                self.assertEqual(calls, ["follow " + self.W])  # le serveur d'abord
                self.assertIn(self.W, json.loads((d / "leaders.json").read_text()))  # puis ce Mac
            finally:
                control.HOSTS = hosts
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
