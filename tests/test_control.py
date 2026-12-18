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
        self.live, self.stop = self.dir / "COPY_LIVE", self.dir / "STOP"
        self.ok = (True, "")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), control.handler(self.dir, self.live, self.stop, "s3cret",
                                                                         check_ready=lambda: self.ok))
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

    def test_jeton_prive(self):
        t = control.token(self.dir)
        self.assertEqual(control.token(self.dir), t)
        self.assertEqual((self.dir / "ui_token").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
