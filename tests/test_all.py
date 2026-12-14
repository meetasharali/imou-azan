"""Run: python -m unittest discover tests"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from imou_azan import audio, prayer, rtsp  # noqa: E402
from tests.mock_camera import MockCamera  # noqa: E402

PORT = 15554


class MockOnPort(MockCamera):
    pass


class TestAudio(unittest.TestCase):
    def test_ulaw_roundtrip(self):
        for v in (0, 100, -100, 1000, -12345, 32000, -32000):
            self.assertLess(abs(audio._DEC[audio._ENC[v + 32768]] - v), max(64, abs(v) * 0.07))

    def test_gain(self):
        b = audio.beep_ulaw()
        self.assertEqual(audio.apply_gain(b, 100), b)
        self.assertEqual(len(audio.apply_gain(b, 50)), len(b))

    def test_bundled_azan(self):
        p = os.path.join(os.path.dirname(audio.__file__), "sounds", "azan.ulaw")
        self.assertGreater(os.path.getsize(p) / audio.RATE, 120)


class TestPrayer(unittest.TestCase):
    def test_karachi_known_day(self):
        t = prayer.calculate(dt.date(2026, 12, 14), 24.8607, 67.0011, "Karachi", "Hanafi")
        pkt = dt.timezone(dt.timedelta(hours=5))  # compare in Karachi time on any machine
        got = {k: v.astimezone(pkt).strftime("%H:%M") for k, v in t.items()}
        # reference: api.aladhan.com method=1 school=1
        self.assertEqual(got, {"Fajr": "05:47", "Sunrise": "07:08", "Dhuhr": "12:27", "Asr": "16:09",
                               "Maghrib": "17:45", "Isha": "19:06"})


class TestRtsp(unittest.TestCase):
    _started = False

    @classmethod
    def setUpClass(cls):
        if TestRtsp._started:
            return
        TestRtsp._started = True
        cls.cam = MockCamera(port=PORT)
        rtsp_stream = rtsp.stream_url
        rtsp.stream_url = lambda ip: rtsp_stream(ip).replace(":554/", f":{PORT}/")
        orig = rtsp.RtspSession.__init__

        def init(self, ip, password=None, user="admin", port=554, timeout=8):
            orig(self, ip, password, user, PORT, timeout)
        rtsp.RtspSession.__init__ = init

    def test_probe(self):
        r = rtsp.probe("127.0.0.1")
        self.assertEqual(r["serial"], "TESTSERIAL123")

    def test_wrong_code(self):
        with self.assertRaises(rtsp.LoginError):
            rtsp.check("127.0.0.1", "WRONG")

    def test_play_beep(self):
        n0 = len(self.cam.packets)
        secs = rtsp.play("127.0.0.1", "TESTCODE99", audio.beep_ulaw())
        time.sleep(0.3)
        pk = self.cam.packets[n0:]
        self.assertGreater(len(pk), 50)
        self.assertEqual(pk[0][1] & 0x7F, 0)  # payload type 0 = PCMU
        self.assertEqual(len(pk[0]), 12 + 160)
        self.assertAlmostEqual(secs, len(pk) * 0.02, places=2)


class TestWeb(unittest.TestCase):
    def test_flow(self):
        from imou_azan.engine import Engine
        from imou_azan.web import serve
        import threading
        d = tempfile.mkdtemp()
        eng = Engine(d)
        httpd = serve(eng, "127.0.0.1", 18080)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:18080"

        def call(path, body=None, cookie=None):
            req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})})
            with urllib.request.urlopen(req) as r:
                return json.loads(r.read()), r.headers.get("Set-Cookie")

        st, _ = call("/api/state")
        self.assertTrue(st["needs_password"])
        _, ck = call("/api/setup-password", {"password": "secret123"})
        ck = ck.split(";")[0]
        call("/api/settings", {"location": {"name": "Karachi", "lat": 24.8607, "lng": 67.0011}, "method": "Karachi", "asr": "Hanafi"}, ck)
        st, _ = call("/api/state", cookie=ck)
        self.assertEqual(len(st["today"]), 5)
        self.assertIsNotNone(st["next"])
        html = urllib.request.urlopen(base + "/").read()
        self.assertIn(b"Azan for IMOU cameras", html)
        httpd.shutdown()


if __name__ == "__main__":
    unittest.main()


class TestEnginePlay(unittest.TestCase):
    def test_play_two_cameras(self):
        from imou_azan.engine import Engine
        TestRtsp.setUpClass()  # patch port + start mock
        d = tempfile.mkdtemp()
        eng = Engine(d)
        eng.add_camera("127.0.0.1", "TESTSERIAL123", "Gate")
        eng.secrets.set("TESTSERIAL123", "TESTCODE99")
        eng.add_camera("127.0.0.1", "", "No code yet")
        eng.play("beep", wait=True)
        logs = "\n".join(eng.logs)
        self.assertIn("Gate (127.0.0.1): done", logs)
        self.assertIn("no safety code saved", logs)
        self.assertIsNone(eng.playing)
