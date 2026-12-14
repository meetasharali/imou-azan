"""Small web page for setup and control (stdlib http.server, no dependencies)."""
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, audio, desktop, prayer

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
UA = {"User-Agent": "imou-azan/" + __version__ + " (+https://github.com/meetasharali/imou-azan)"}


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def _get_json(url, timeout=10):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def geocode(q):
    url = "https://nominatim.openstreetmap.org/search?format=json&limit=5&q=" + urllib.parse.quote(q)
    return [{"name": r["display_name"], "lat": float(r["lat"]), "lng": float(r["lon"])} for r in _get_json(url)]


def detect_location():
    for url in ("https://ipwho.is/", "http://ip-api.com/json/"):
        try:
            d = _get_json(url, 8)
            lat, lng = d.get("latitude", d.get("lat")), d.get("longitude", d.get("lon"))
            if lat is not None:
                name = ", ".join(x for x in [d.get("city"), d.get("country")] if x)
                return {"name": name, "lat": float(lat), "lng": float(lng)}
        except Exception:
            continue
    raise ValueError("Could not detect location from the internet connection. Search for your city instead.")


def make_handler(engine):
    sess_file = os.path.join(engine.data_dir, "sessions.json")
    try:
        with open(sess_file, "r", encoding="utf-8") as f:
            sessions = set(json.load(f))
    except (OSError, ValueError):
        sessions = set()

    def save_sessions():
        try:
            with open(sess_file, "w", encoding="utf-8") as f:
                json.dump(sorted(sessions)[-50:], f)
            if os.name != "nt":
                os.chmod(sess_file, 0o600)
        except OSError:
            pass

    class Handler(BaseHTTPRequestHandler):
        server_version = "imou-azan"

        def log_message(self, *a):
            pass

        # --- helpers -------------------------------------------------------
        def _send(self, code, body, ctype="application/json", headers=None):
            data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n else b""

        def _json(self):
            try:
                return json.loads(self._body().decode("utf-8") or "{}")
            except ValueError:
                return {}

        def _authed(self):
            if not engine.cfg["auth"].get("hash"):
                return False
            c = self.headers.get("Cookie", "")
            for part in c.split(";"):
                k, _, v = part.strip().partition("=")
                if k == "azan_session" and v in sessions:
                    return True
            return False

        def _new_session(self):
            tok = secrets.token_urlsafe(24)
            sessions.add(tok)
            save_sessions()
            return {"Set-Cookie": f"azan_session={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"}

        # --- routes ----------------------------------------------------------
        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path in ("/", "/index.html"):
                with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if path == "/api/state":
                return self._send(200, self._state())
            return self._send(404, {"error": "not found"})

        def _state(self):
            has_pw = bool(engine.cfg["auth"].get("hash"))
            st = {"version": __version__, "needs_password": not has_pw, "logged_in": self._authed()}
            if not st["logged_in"]:
                return st
            cfg = engine.cfg
            items, sunrise = engine.schedule()
            up = engine.upcoming()
            st.update({
                "now": dt.datetime.now().astimezone().isoformat(),
                "tz": dt.datetime.now().astimezone().strftime("%Z (UTC%z)"),
                "location": cfg["location"], "method": cfg["method"], "asr": cfg["asr"],
                "methods": {k: v["name"] for k, v in prayer.METHODS.items()},
                "prayers": cfg["prayers"],
                "today": [{"prayer": i["prayer"], "time": i["time"].strftime("%H:%M"), "enabled": i["enabled"],
                           "fixed": i["fixed"]} for i in items],
                "sunrise": sunrise.strftime("%H:%M") if sunrise else None,
                "next": {"prayer": up["prayer"], "time": up["time"].isoformat()} if up else None,
                "cameras": [dict(c, has_code=engine.secrets.has(c["id"])) for c in cfg["cameras"]],
                "audio": cfg["audio"], "playing": engine.playing,
                "logs": list(engine.logs)[-60:],
                "ffmpeg": bool(audio.ffmpeg_path()),
                "desktop": {"supported": desktop.supported(), "autostart": desktop.autostart_enabled(),
                            "keep_awake": bool(cfg.get("keep_awake", True))},
            })
            return st

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            try:
                if path == "/api/setup-password":
                    if engine.cfg["auth"].get("hash"):
                        return self._send(403, {"error": "Password already set"})
                    pw = self._json().get("password", "")
                    if len(pw) < 6:
                        return self._send(400, {"error": "Use at least 6 characters"})
                    salt = secrets.token_hex(16)
                    engine.cfg["auth"] = {"hash": _hash(pw, salt), "salt": salt}
                    engine.save()
                    return self._send(200, {"ok": True}, headers=self._new_session())
                if path == "/api/login":
                    pw = self._json().get("password", "")
                    a = engine.cfg["auth"]
                    if a.get("hash") and hmac.compare_digest(_hash(pw, a["salt"]), a["hash"]):
                        return self._send(200, {"ok": True}, headers=self._new_session())
                    return self._send(401, {"error": "Wrong password"})
                if not self._authed():
                    return self._send(401, {"error": "Please log in"})
                return self._route(path)
            except Exception as e:
                return self._send(400, {"error": str(e)})

        def _route(self, path):
            e = engine
            if path == "/api/settings":
                d = self._json()
                with e.lock:
                    if "location" in d:
                        loc = d["location"]
                        e.cfg["location"] = {"name": loc.get("name", ""), "lat": float(loc["lat"]), "lng": float(loc["lng"])}
                    if d.get("method") in prayer.METHODS:
                        e.cfg["method"] = d["method"]
                    if d.get("asr") in ("Hanafi", "Shafi"):
                        e.cfg["asr"] = d["asr"]
                    for p, pc in (d.get("prayers") or {}).items():
                        if p in e.cfg["prayers"]:
                            fixed = (pc.get("fixed") or "").strip()
                            if fixed:
                                dt.datetime.strptime(fixed, "%H:%M")
                            e.cfg["prayers"][p] = {"enabled": bool(pc.get("enabled", True)),
                                                   "offset": int(pc.get("offset") or 0), "fixed": fixed}
                    e.save()
                e.log("Settings saved")
                return self._send(200, {"ok": True})
            if path == "/api/desktop":
                d = self._json()
                if "autostart" in d:
                    desktop.set_autostart(bool(d["autostart"]))
                    e.log("Start with Windows: " + ("on" if d["autostart"] else "off"))
                if "keep_awake" in d:
                    with e.lock:
                        e.cfg["keep_awake"] = bool(d["keep_awake"])
                        e.save()
                    desktop.keep_awake(bool(d["keep_awake"]))
                    e.log("Keep computer awake: " + ("on" if d["keep_awake"] else "off"))
                return self._send(200, {"ok": True})
            if path == "/api/location/search":
                return self._send(200, {"results": geocode(self._json().get("q", ""))})
            if path == "/api/location/detect":
                return self._send(200, detect_location())
            if path == "/api/scan":
                r = e.scan()
                return self._send(200, {"network": r["network"], "found": len(r["cameras"])})
            if path == "/api/camera/add":
                d = self._json()
                cam = e.add_camera(d["ip"].strip(), "", d.get("name", ""))
                return self._send(200, cam)
            if path == "/api/camera/update":
                d = self._json()
                cam = e.camera(d["id"])
                if not cam:
                    return self._send(404, {"error": "Unknown camera"})
                with e.lock:
                    for k in ("name", "ip"):
                        if d.get(k):
                            cam[k] = str(d[k]).strip()
                    if "enabled" in d:
                        cam["enabled"] = bool(d["enabled"])
                    if "volume" in d:
                        cam["volume"] = max(10, min(200, int(d["volume"])))
                    e.save()
                return self._send(200, {"ok": True})
            if path == "/api/camera/code":
                d = self._json()
                code = (d.get("code") or "").strip()
                if not code:
                    return self._send(400, {"error": "Enter the safety code"})
                from . import rtsp
                cam = e.camera(d["id"])
                try:
                    rtsp.check(cam["ip"], code)  # raises on wrong code / no speaker channel
                except Exception as ex:
                    e.log(f"{cam['name']} ({cam['ip']}): code check failed - {type(ex).__name__}: {ex}")
                    raise
                e.secrets.set(d["id"], code)
                e.log(f"{cam['name']}: safety code saved and login confirmed")
                return self._send(200, {"ok": True})
            if path == "/api/camera/test":
                d = self._json()
                e.play("beep", [d["id"]], wait=True)
                cam = e.camera(d["id"])
                status = [l for l in list(e.logs)[-3:] if cam and cam["ip"] in l]
                if status and ("FAILED" in status[-1] or "no safety code" in status[-1]):
                    return self._send(400, {"error": status[-1].split(": ", 2)[-1]})
                return self._send(200, {"ok": True})
            if path == "/api/camera/delete":
                d = self._json()
                with e.lock:
                    e.cfg["cameras"] = [c for c in e.cfg["cameras"] if c["id"] != d["id"]]
                    e.secrets.delete(d["id"])
                    e.save()
                return self._send(200, {"ok": True})
            if path == "/api/play":
                e.play(self._json().get("what", "azan"))
                return self._send(200, {"ok": True})
            if path == "/api/stop":
                e.stop()
                return self._send(200, {"ok": True})
            if path.startswith("/api/audio/"):
                slot = path.rsplit("/", 1)[-1]
                if slot not in ("azan", "fajr"):
                    return self._send(404, {"error": "unknown slot"})
                name = urllib.parse.unquote(self.headers.get("X-Filename", "upload"))
                body = self._body()
                if not body:
                    e.clear_audio(slot)
                    return self._send(200, {"ok": True, "reset": True})
                suffix = os.path.splitext(name)[1] or ".bin"
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tf:
                    tf.write(body)
                try:
                    secs = e.set_audio(slot, tf.name, name)
                finally:
                    os.unlink(tf.name)
                return self._send(200, {"ok": True, "seconds": secs})
            if path == "/api/password":
                d = self._json()
                a = e.cfg["auth"]
                if not hmac.compare_digest(_hash(d.get("old", ""), a["salt"]), a["hash"]):
                    return self._send(401, {"error": "Current password is wrong"})
                if len(d.get("new", "")) < 6:
                    return self._send(400, {"error": "Use at least 6 characters"})
                salt = secrets.token_hex(16)
                e.cfg["auth"] = {"hash": _hash(d["new"], salt), "salt": salt}
                e.save()
                sessions.clear()
                save_sessions()
                return self._send(200, {"ok": True}, headers=self._new_session())
            return self._send(404, {"error": "not found"})

    return Handler


def serve(engine, host="0.0.0.0", port=8080):
    httpd = ThreadingHTTPServer((host, port), make_handler(engine))
    httpd.daemon_threads = True
    return httpd
