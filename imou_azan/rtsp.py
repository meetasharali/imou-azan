"""Send audio to an IMOU (Dahua-based) camera speaker over the local network.

Uses the camera's own RTSP server and the ONVIF audio "backchannel":
DESCRIBE (Require: www.onvif.org/ver20/backchannel) -> SETUP the sendonly audio
track over TCP -> PLAY -> stream RTP packets of G.711 mu-law (PCMU, 8 kHz).
"""
import hashlib
import os
import random
import re
import select
import socket
import struct
import time

BACKCHANNEL = "Require: www.onvif.org/ver20/backchannel\r\n"
USER_AGENT = "imou-azan"


class CameraError(Exception):
    pass


class LoginError(CameraError):
    pass


def _md5(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


class RtspSession:
    def __init__(self, ip, password=None, user="admin", port=554, timeout=8):
        self.ip, self.port, self.user, self.password = ip, port, user, password
        self.timeout = timeout
        self.sock = socket.create_connection((ip, port), timeout=timeout)
        self.buf = b""
        self.cseq = 0
        self.session = None
        self.auth = None  # dict(realm, nonce, qop, opaque)
        self.nc = 0

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    # --- protocol helpers -------------------------------------------------
    def _auth_header(self, method, url):
        if not self.auth:
            return ""
        a = self.auth
        ha1 = _md5(f"{self.user}:{a['realm']}:{self.password}")
        ha2 = _md5(f"{method}:{url}")
        h = f'Authorization: Digest username="{self.user}", realm="{a["realm"]}", nonce="{a["nonce"]}", uri="{url}"'
        if a.get("qop"):
            self.nc += 1
            nc = f"{self.nc:08x}"
            cnonce = os.urandom(8).hex()
            resp = _md5(f"{ha1}:{a['nonce']}:{nc}:{cnonce}:auth:{ha2}")
            h += f', qop=auth, nc={nc}, cnonce="{cnonce}"'
        else:
            resp = _md5(f"{ha1}:{a['nonce']}:{ha2}")
        h += f', response="{resp}"'
        if a.get("opaque"):
            h += f', opaque="{a["opaque"]}"'
        return h + "\r\n"

    def _build(self, method, url, extra=""):
        self.cseq += 1
        req = f"{method} {url} RTSP/1.0\r\nCSeq: {self.cseq}\r\nUser-Agent: {USER_AGENT}\r\n"
        if self.session:
            req += f"Session: {self.session}\r\n"
        req += self._auth_header(method, url) + extra + "\r\n"
        return req.encode()

    def _read_response(self):
        deadline = time.time() + self.timeout
        while True:
            # skip interleaved binary frames ($ ch len16 payload)
            while self.buf[:1] == b"$":
                if len(self.buf) < 4:
                    break
                ln = struct.unpack(">H", self.buf[2:4])[0]
                if len(self.buf) < 4 + ln:
                    break
                self.buf = self.buf[4 + ln:]
            i = self.buf.find(b"RTSP/1.0")
            if i > 0 and self.buf[:1] != b"$":
                self.buf = self.buf[i:]
            j = self.buf.find(b"\r\n\r\n")
            if self.buf.startswith(b"RTSP/1.0") and j >= 0:
                head = self.buf[:j].decode(errors="replace")
                m = re.search(r"(?im)^Content-Length:\s*(\d+)", head)
                ln = int(m.group(1)) if m else 0
                if len(self.buf) >= j + 4 + ln:
                    body = self.buf[j + 4:j + 4 + ln].decode(errors="replace")
                    self.buf = self.buf[j + 4 + ln:]
                    return head, body
            left = deadline - time.time()
            if left <= 0:
                raise CameraError(f"Camera {self.ip} did not answer in time")
            self.sock.settimeout(left)
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                raise CameraError(f"Camera {self.ip} did not answer in time")
            if not chunk:
                raise CameraError(f"Camera {self.ip} closed the connection")
            self.buf += chunk

    def request(self, method, url, extra=""):
        self.sock.sendall(self._build(method, url, extra))
        head, body = self._read_response()
        status = int(head.split(" ", 2)[1])
        if status == 401 and self.password is not None and not self.auth:
            hdr = re.search(r'(?i)WWW-Authenticate:\s*Digest\s+(.*)', head)
            if hdr:
                params = dict(re.findall(r'(\w+)="?([^",]*)"?', hdr.group(1)))
                self.auth = {"realm": params.get("realm", ""), "nonce": params.get("nonce", ""),
                             "qop": "auth" if "auth" in params.get("qop", "") else None,
                             "opaque": params.get("opaque")}
                self.sock.sendall(self._build(method, url, extra))
                head, body = self._read_response()
                status = int(head.split(" ", 2)[1])
        return status, head, body


def stream_url(ip):
    return f"rtsp://{ip}:554/cam/realmonitor?channel=1&subtype=0&unicast=true&proto=Onvif"


def probe(ip, timeout=3):
    """Ask the camera who it is without a password. Returns dict or None."""
    try:
        s = RtspSession(ip, None, timeout=timeout)
    except OSError:
        return None
    try:
        status, head, _ = s.request("DESCRIBE", stream_url(ip), BACKCHANNEL + "Accept: application/sdp\r\n")
    except (CameraError, OSError, ValueError, IndexError):
        return None
    finally:
        s.close()
    realm = re.search(r'realm="([^"]*)"', head)
    realm = realm.group(1) if realm else ""
    serial = realm[len("Login to "):] if realm.startswith("Login to ") else ""
    return {"ip": ip, "status": status, "realm": realm, "serial": serial,
            "imou": bool(serial) or "dahua" in head.lower()}


def _open_backchannel(ip, password):
    s = RtspSession(ip, password)
    url = stream_url(ip)
    status, head, sdp = s.request("DESCRIBE", url, BACKCHANNEL + "Accept: application/sdp\r\n")
    if status == 401:
        s.close()
        raise LoginError("The camera refused this code. On many IMOU models you must first turn on "
                         "ONVIF/RTSP (local network access) in the Imou Life app under the camera's settings; "
                         "if it asks you to set a password there, use that password here. "
                         "After several wrong tries the camera may block logins for about 30 minutes.")
    if status != 200:
        s.close()
        raise CameraError(f"Camera answered {status} to DESCRIBE")
    track = None
    for block in re.split(r"(?m)^m=", sdp)[1:]:
        if re.search(r"(?m)^a=sendonly", block):
            m = re.search(r"(?m)^a=control:(\S+)", block)
            track = m.group(1) if m else None
            pts = block.split("\r\n", 1)[0].split()[3:]
            break
    if not track:
        s.close()
        raise CameraError("This camera does not offer a speaker channel (no audio backchannel)")
    m = re.search(r"(?im)^Content-Base:\s*(\S+)", head)
    base = m.group(1) if m else url + "/"
    if not base.endswith("/"):
        base += "/"
    setup_url = track if track.startswith("rtsp://") else base + track
    status, head, _ = s.request("SETUP", setup_url, BACKCHANNEL + "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n")
    if status != 200:
        s.close()
        raise CameraError(f"Camera refused the speaker channel ({status})")
    m = re.search(r"(?im)^Session:\s*([^;\r\n]+)", head)
    s.session = m.group(1).strip() if m else None
    m = re.search(r"interleaved=(\d+)", head)
    chan = int(m.group(1)) if m else 0
    status, head, _ = s.request("PLAY", base, BACKCHANNEL + "Range: npt=0.000-\r\n")
    if status != 200:
        s.close()
        raise CameraError(f"Camera refused PLAY ({status})")
    return s, base, chan, ("0" in pts) if pts else True


def check(ip, password):
    """Log in and confirm a speaker channel exists, without playing anything."""
    s, base, chan, pcmu = _open_backchannel(ip, password)
    try:
        s.sock.sendall(s._build("TEARDOWN", base))
    except OSError:
        pass
    s.close()
    return True


def play(ip, password, ulaw, stop_event=None, start_at=None):
    """Stream mu-law bytes to the camera speaker in real time. Returns seconds played."""
    s, base, chan, _ = _open_backchannel(ip, password)
    try:
        if start_at:
            while time.time() < start_at:
                time.sleep(0.005)
        per = 160  # 20 ms at 8 kHz
        seq = random.randint(0, 60000)
        ts = random.randint(0, 1_000_000)
        ssrc = random.randint(1, 2_000_000_000)
        t0 = time.perf_counter()
        next_keepalive = 20.0
        packets = (len(ulaw) + per - 1) // per
        sent = 0
        s.sock.setblocking(True)
        for p in range(packets):
            if stop_event is not None and stop_event.is_set():
                break
            target = t0 + p * 0.02
            delay = target - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            chunk = ulaw[p * per:(p + 1) * per]
            if len(chunk) < per:
                chunk += b"\xff" * (per - len(chunk))
            rtp = struct.pack(">BBHII", 0x80, 0x80 if p == 0 else 0x00, seq, ts, ssrc) + chunk
            s.sock.sendall(b"$" + bytes([chan]) + struct.pack(">H", len(rtp)) + rtp)
            seq = (seq + 1) & 0xFFFF
            ts = (ts + per) & 0xFFFFFFFF
            sent += 1
            # drain anything the camera sends back so its buffer never fills
            r, _, _ = select.select([s.sock], [], [], 0)
            if r:
                try:
                    if not s.sock.recv(65536):
                        raise CameraError("Camera closed the connection while playing")
                except BlockingIOError:
                    pass
            if time.perf_counter() - t0 >= next_keepalive:
                s.sock.sendall(s._build("GET_PARAMETER", base))
                next_keepalive += 20.0
        time.sleep(0.6)
        try:
            s.sock.sendall(s._build("TEARDOWN", base))
        except OSError:
            pass
        return sent * 0.02
    finally:
        s.close()
