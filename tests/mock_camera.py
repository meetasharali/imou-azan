"""A fake IMOU camera RTSP server for tests: digest login + ONVIF audio backchannel (same SDP as a real Cruiser SC)."""
import hashlib
import re
import socket
import struct
import threading

SDP = (
    "v=0\r\no=- 1 1 IN IP4 0.0.0.0\r\ns=Media Server\r\nc=IN IP4 0.0.0.0\r\nt=0 0\r\na=control:*\r\n"
    "m=video 0 RTP/AVP 98\r\na=control:trackID=0\r\na=rtpmap:98 H265/90000\r\na=recvonly\r\n"
    "m=audio 0 RTP/AVP 97\r\na=control:trackID=1\r\na=rtpmap:97 MPEG4-GENERIC/16000\r\na=recvonly\r\n"
    "m=audio 0 RTP/AVP 8 100 101 102 0 103 97 104\r\na=control:trackID=5\r\na=rtpmap:0 PCMU/8000\r\na=sendonly\r\n"
)


class MockCamera:
    def __init__(self, host="127.0.0.1", port=554, password="TESTCODE99", serial="TESTSERIAL123"):
        self.password, self.serial = password, serial
        self.realm = "Login to " + serial
        self.nonce = "abc123"
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind((host, port))
        self.srv.listen(5)
        self.packets = []
        self.methods = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(c,), daemon=True).start()

    def _ok_auth(self, req, method):
        m = re.search(r'Authorization: Digest (.*)', req)
        if not m:
            return False
        p = dict(re.findall(r'(\w+)="?([^",]*)"?', m.group(1)))
        ha1 = hashlib.md5(f"admin:{self.realm}:{self.password}".encode()).hexdigest()
        ha2 = hashlib.md5(f"{method}:{p['uri']}".encode()).hexdigest()
        return p.get("response") == hashlib.md5(f"{ha1}:{self.nonce}:{ha2}".encode()).hexdigest()

    def _client(self, c):
        buf = b""
        while True:
            try:
                d = c.recv(65536)
            except OSError:
                return
            if not d:
                return
            buf += d
            while True:
                if buf[:1] == b"$":
                    if len(buf) < 4:
                        break
                    ln = struct.unpack(">H", buf[2:4])[0]
                    if len(buf) < 4 + ln:
                        break
                    self.packets.append(buf[4:4 + ln])
                    buf = buf[4 + ln:]
                    continue
                j = buf.find(b"\r\n\r\n")
                if j < 0:
                    break
                req = buf[:j].decode()
                buf = buf[j + 4:]
                method = req.split(" ", 1)[0]
                cseq = re.search(r"CSeq: (\d+)", req).group(1)
                self.methods.append(method)
                if not self._ok_auth(req, method):
                    c.sendall((f"RTSP/1.0 401 Unauthorized\r\nCSeq: {cseq}\r\nWWW-Authenticate: Digest realm=\"{self.realm}\",nonce=\"{self.nonce}\"\r\n\r\n").encode())
                    continue
                if method == "DESCRIBE":
                    c.sendall((f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nContent-Base: rtsp://127.0.0.1:554/cam/realmonitor?channel=1&subtype=0&unicast=true&proto=Onvif/\r\nContent-Type: application/sdp\r\nContent-Length: {len(SDP)}\r\n\r\n{SDP}").encode())
                elif method == "SETUP":
                    c.sendall(f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nSession: 1234567;timeout=60\r\nTransport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n\r\n".encode())
                else:
                    c.sendall(f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nSession: 1234567\r\n\r\n".encode())

    def close(self):
        self.srv.close()
