"""Settings, scheduler and player: the part that runs 24/7."""
import collections
import copy
import datetime as dt
import json
import os
import sys
import threading
import time

from . import audio, discovery, prayer, rtsp
from .secretstore import SecretStore

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
LATE_WINDOW_MIN = 3  # if the box was off/asleep, don't play an azan more than 3 minutes late


def default_data_dir():
    if os.environ.get("IMOU_AZAN_DATA"):
        return os.environ["IMOU_AZAN_DATA"]
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "imou-azan")
    return os.path.join(os.path.expanduser("~"), ".imou-azan")


DEFAULT_CONFIG = {
    "location": {"name": "", "lat": None, "lng": None},
    "method": "Karachi",
    "asr": "Shafi",
    "prayers": {p: {"enabled": True, "offset": 0, "fixed": ""} for p in prayer.PRAYERS},
    "cameras": [],
    "audio": {"azan": "", "fajr": ""},
    "auth": {"hash": "", "salt": ""},
    "keep_awake": True,
}


class Engine:
    def __init__(self, data_dir=None):
        self.data_dir = data_dir or default_data_dir()
        os.makedirs(os.path.join(self.data_dir, "audio"), exist_ok=True)
        self.cfg_path = os.path.join(self.data_dir, "config.json")
        self.state_path = os.path.join(self.data_dir, "state.json")
        self.secrets = SecretStore(self.data_dir)
        self.lock = threading.RLock()
        self.logs = collections.deque(maxlen=300)
        self.cfg = self._load_config()
        self.state = self._load_json(self.state_path, {"fired": []})
        self.playing = None  # {"what":..., "started":..., "cams": {id: status}}
        self.stop_event = threading.Event()
        self._thread = None

    # --- persistence ----------------------------------------------------
    def _load_json(self, path, default):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return copy.deepcopy(default)

    def _load_config(self):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        saved = self._load_json(self.cfg_path, {})
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
        for p in prayer.PRAYERS:
            cfg["prayers"].setdefault(p, {"enabled": True, "offset": 0, "fixed": ""})
        return cfg

    def save(self):
        with self.lock:
            tmp = self.cfg_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=2)
            os.replace(tmp, self.cfg_path)

    def _save_state(self):
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump(self.state, f)

    def log(self, msg):
        line = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "  " + msg
        self.logs.append(line)
        try:
            with open(os.path.join(self.data_dir, "azan.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        try:
            print(line, flush=True)
        except Exception:
            pass

    # --- cameras ----------------------------------------------------------
    def camera(self, cam_id):
        for c in self.cfg["cameras"]:
            if c["id"] == cam_id:
                return c
        return None

    def add_camera(self, ip, serial="", name=""):
        with self.lock:
            cid = serial or ip
            existing = self.camera(cid)
            if existing:
                existing["ip"] = ip
            else:
                n = len(self.cfg["cameras"]) + 1
                self.cfg["cameras"].append({"id": cid, "name": name or f"Camera {n}", "ip": ip,
                                            "serial": serial, "enabled": True, "volume": 100})
            self.save()
            return self.camera(cid)

    def scan(self):
        res = discovery.scan()
        added = 0
        with self.lock:
            for r in res["cameras"]:
                cid = r["serial"] or r["ip"]
                cam = self.camera(cid)
                if cam:
                    if cam["ip"] != r["ip"]:
                        self.log(f"{cam['name']}: address changed {cam['ip']} -> {r['ip']}")
                        cam["ip"] = r["ip"]
                else:
                    self.add_camera(r["ip"], r["serial"])
                    added += 1
            self.save()
        self.log(f"Scan of {res['network']}: {len(res['cameras'])} camera(s) found, {added} new")
        return res

    def test_camera(self, cam_id, code=None):
        cam = self.camera(cam_id)
        if not cam:
            raise ValueError("Unknown camera")
        code = code or self.secrets.get(cam_id)
        if not code:
            raise ValueError("Enter this camera's safety code first")
        secs = rtsp.play(cam["ip"], code, audio.apply_gain(audio.beep_ulaw(), cam.get("volume", 100)))
        if code:
            self.secrets.set(cam_id, code)
        self.log(f"{cam['name']} ({cam['ip']}): test beep OK")
        return secs

    # --- audio --------------------------------------------------------------
    def audio_file(self, slot):
        custom = os.path.join(self.data_dir, "audio", slot + ".ulaw")
        if self.cfg["audio"].get(slot) and os.path.exists(custom):
            return custom
        if slot == "fajr":
            return self.audio_file("azan")
        return os.path.join(PKG_DIR, "sounds", "azan.ulaw")

    def set_audio(self, slot, src_path, original_name):
        dst = os.path.join(self.data_dir, "audio", slot + ".ulaw")
        audio.convert_file(src_path, dst)
        with self.lock:
            self.cfg["audio"][slot] = original_name
            self.save()
        secs = os.path.getsize(dst) / audio.RATE
        self.log(f"New {slot} audio: {original_name} ({secs:.0f} s)")
        return secs

    def clear_audio(self, slot):
        with self.lock:
            self.cfg["audio"][slot] = ""
            self.save()

    # --- playing --------------------------------------------------------------
    def play(self, what="azan", cam_ids=None, wait=False):
        """what: azan | fajr | test (first 10 s) | beep"""
        with self.lock:
            if self.playing:
                raise RuntimeError("Already playing")
            cams = [c for c in self.cfg["cameras"] if c.get("enabled", True) and (cam_ids is None or c["id"] in cam_ids)]
            if not cams:
                raise RuntimeError("No cameras enabled")
            if what == "beep":
                data = audio.beep_ulaw()
            else:
                data = open(self.audio_file("fajr" if what == "fajr" else "azan"), "rb").read()
                if what == "test":
                    data = data[:audio.RATE * 10]
            self.stop_event.clear()
            self.playing = {"what": what, "started": time.time(), "cams": {c["id"]: "starting" for c in cams}}
        t = threading.Thread(target=self._play_all, args=(what, cams, data), daemon=True)
        t.start()
        if wait:
            t.join()

    def _play_one(self, cam, data, start_at):
        code = self.secrets.get(cam["id"])
        if not code:
            self.playing["cams"][cam["id"]] = "no safety code saved"
            return
        payload = audio.apply_gain(data, cam.get("volume", 100))
        for attempt in (1, 2):
            try:
                self.playing["cams"][cam["id"]] = "playing"
                secs = rtsp.play(cam["ip"], code, payload, self.stop_event, start_at if attempt == 1 else None)
                self.playing["cams"][cam["id"]] = f"done ({secs:.0f} s)"
                return
            except rtsp.LoginError as e:
                self.playing["cams"][cam["id"]] = f"FAILED: {e}"
                return
            except (OSError, rtsp.CameraError) as e:
                if attempt == 1:
                    # maybe the router gave the camera a new address: look for it by serial
                    if cam.get("serial"):
                        try:
                            self.scan()
                        except Exception:
                            pass
                    time.sleep(2)
                    continue
                self.playing["cams"][cam["id"]] = f"FAILED: {e}"

    def _play_all(self, what, cams, data):
        self.log(f"Playing {what} on {len(cams)} camera(s)")
        start_at = time.time() + 1.5  # start all cameras together
        threads = [threading.Thread(target=self._play_one, args=(c, data, start_at), daemon=True) for c in cams]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for c in cams:
            self.log(f"  {c['name']} ({c['ip']}): {self.playing['cams'].get(c['id'])}")
        with self.lock:
            self.playing = None

    def stop(self):
        self.stop_event.set()

    # --- schedule ---------------------------------------------------------------
    def located(self):
        loc = self.cfg["location"]
        return loc.get("lat") is not None and loc.get("lng") is not None

    def schedule(self, day=None):
        if not self.located():
            return [], None
        return prayer.schedule_for(day or dt.date.today(), self.cfg)

    def upcoming(self):
        if not self.located():
            return None
        now = dt.datetime.now().astimezone()
        for d in (0, 1):
            items, _ = self.schedule(dt.date.today() + dt.timedelta(days=d))
            for it in items:
                if it["enabled"] and it["time"] > now:
                    return it
        return None

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        from . import desktop
        if desktop.supported() and self.cfg.get("keep_awake", True):
            desktop.keep_awake(True)
        self.log("Azan scheduler started")

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:  # never let the scheduler die
                self.log(f"Scheduler error: {e}")
            time.sleep(1)

    def _tick(self):
        if not self.located():
            return
        now = dt.datetime.now().astimezone()
        items, _ = self.schedule(now.date())
        for it in items:
            key = it["time"].strftime("%Y-%m-%d ") + it["prayer"]
            if not it["enabled"] or key in self.state["fired"]:
                continue
            late = (now - it["time"]).total_seconds()
            if 0 <= late <= LATE_WINDOW_MIN * 60:
                self.state["fired"] = (self.state["fired"] + [key])[-20:]
                self._save_state()
                what = "fajr" if it["prayer"] == "Fajr" else "azan"
                self.log(f"Time for {it['prayer']} ({it['time'].strftime('%H:%M')})")
                try:
                    self.play(what)
                except RuntimeError as e:
                    self.log(f"Could not play {it['prayer']}: {e}")
            elif late > LATE_WINDOW_MIN * 60 and late < 3600:
                self.state["fired"] = (self.state["fired"] + [key])[-20:]
                self._save_state()
                self.log(f"Not played: {it['prayer']} ({it['time'].strftime('%H:%M')}) - the app was not running or not set up at that time")
