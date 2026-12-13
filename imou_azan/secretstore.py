"""Stores camera safety codes on this device only.

Windows: encrypted with DPAPI (only this Windows user on this PC can read them).
Linux/Android/macOS: stored in a file readable only by this user (chmod 600).
Codes are never sent to the web page.
"""
import base64
import json
import os
import sys

_IS_WIN = sys.platform.startswith("win")

if _IS_WIN:
    import ctypes
    from ctypes import wintypes

    class _BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _blob(data):
        buf = ctypes.create_string_buffer(data, len(data))
        return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _protect(data, decrypt=False):
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        inp, _keep = _blob(data)
        out = _BLOB()
        fn = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
        if not fn(ctypes.byref(inp), None, None, None, None, 0x01, ctypes.byref(out)):
            raise OSError("Windows could not " + ("decrypt" if decrypt else "encrypt") + " the camera codes")
        res = ctypes.string_at(out.pbData, out.cbData)
        kernel32.LocalFree(out.pbData)
        return res


class SecretStore:
    def __init__(self, data_dir):
        self.path = os.path.join(data_dir, "camera-codes.dat")

    def _load(self):
        if not os.path.exists(self.path):
            return {}
        raw = open(self.path, "rb").read()
        if _IS_WIN:
            raw = _protect(raw, decrypt=True)
        else:
            raw = base64.b64decode(raw)
        return json.loads(raw.decode("utf-8"))

    def _save(self, d):
        raw = json.dumps(d).encode("utf-8")
        raw = _protect(raw) if _IS_WIN else base64.b64encode(raw)
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(raw)
        if not _IS_WIN:
            os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def get(self, cam_id):
        return self._load().get(cam_id)

    def set(self, cam_id, code):
        d = self._load()
        d[cam_id] = code
        self._save(d)

    def delete(self, cam_id):
        d = self._load()
        if d.pop(cam_id, None) is not None:
            self._save(d)

    def has(self, cam_id):
        return cam_id in self._load()

    def rename(self, old, new):
        d = self._load()
        if old in d:
            d[new] = d.pop(old)
            self._save(d)
