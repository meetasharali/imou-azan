"""Audio helpers: G.711 mu-law encode/decode, WAV reading, optional FFmpeg conversion, test tones."""
import math
import os
import shutil
import struct
import subprocess
import wave

RATE = 8000  # cameras take 8 kHz G.711 mu-law (PCMU)


def _encode_sample(x):
    sign = 0
    if x < 0:
        x = -x
        sign = 0x80
    if x > 32635:
        x = 32635
    x += 0x84
    exp = 7
    mask = 0x4000
    while (x & mask) == 0 and exp > 0:
        exp -= 1
        mask >>= 1
    mant = (x >> (exp + 3)) & 0x0F
    return (~(sign | (exp << 4) | mant)) & 0xFF


def _decode_sample(u):
    u = ~u & 0xFF
    sign = u & 0x80
    exp = (u >> 4) & 0x07
    mant = u & 0x0F
    x = ((mant << 3) + 0x84) << exp
    x -= 0x84
    return -x if sign else x


# lookup tables
_ENC = bytes(_encode_sample(v) for v in range(-32768, 32768))
_DEC = [_decode_sample(u) for u in range(256)]


def encode_ulaw(samples):
    return bytes(_ENC[max(-32768, min(32767, int(s))) + 32768] for s in samples)


def apply_gain(ulaw, percent):
    """Return mu-law bytes with volume scaled to `percent` (100 = unchanged)."""
    percent = int(percent or 100)
    if percent == 100:
        return ulaw
    g = percent / 100.0
    table = bytes(_ENC[max(-32768, min(32767, int(_DEC[u] * g))) + 32768] for u in range(256))
    return ulaw.translate(table)


def beep_ulaw(beeps=3, hz=1000, amp=0.3):
    """A short 'beep beep beep' used to test a camera."""
    out = []
    def silence(sec): out.extend([0] * int(sec * RATE))
    def tone(sec):
        n = int(sec * RATE)
        fade = 80
        for k in range(n):
            env = min(1.0, k / fade, (n - k) / fade)
            out.append(amp * 32767 * env * math.sin(2 * math.pi * hz * k / RATE))
    silence(0.3)
    for i in range(beeps):
        tone(0.3)
        silence(0.2)
    silence(0.2)
    return encode_ulaw(out)


def ffmpeg_path():
    p = shutil.which("ffmpeg")
    if p:
        return p
    local = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "ffmpeg.exe")
    return local if os.path.exists(local) else None


FILTER = "highpass=f=180,lowpass=f=3600,loudnorm=I=-14:TP=-1.5:LRA=11"


def convert_file(src, dst):
    """Convert any audio file to 8 kHz mono mu-law at `dst`. Uses FFmpeg if present, else WAV only."""
    ff = ffmpeg_path()
    if ff:
        r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-af", FILTER,
                            "-ar", str(RATE), "-ac", "1", "-f", "mulaw", dst], capture_output=True, timeout=300)
        if r.returncode != 0:
            raise ValueError("FFmpeg could not read this file: " + r.stderr.decode(errors="ignore")[-300:])
        return
    if not src.lower().endswith(".wav"):
        raise ValueError("Without FFmpeg only .wav files can be used. Install FFmpeg for MP3/OGG/M4A.")
    samples = read_wav_mono_8k(src)
    peak = max(1, max(abs(s) for s in samples))
    g = 0.9 * 32767 / peak
    with open(dst, "wb") as f:
        f.write(encode_ulaw(s * g for s in samples))


def read_wav_mono_8k(path):
    with wave.open(path, "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:
        vals = [(b - 128) << 8 for b in raw]
    elif width == 2:
        vals = list(struct.unpack("<%dh" % (len(raw) // 2), raw))
    elif width == 3:
        vals = [int.from_bytes(raw[i:i + 3], "little", signed=True) >> 8 for i in range(0, len(raw), 3)]
    elif width == 4:
        vals = [v >> 16 for v in struct.unpack("<%di" % (len(raw) // 4), raw)]
    else:
        raise ValueError("Unsupported WAV format")
    mono = [sum(vals[i:i + ch]) / ch for i in range(0, len(vals), ch)]
    if rate == RATE:
        return mono
    step = rate / RATE
    out, pos = [], 0.0
    while pos < len(mono) - 1:
        i = int(pos)
        frac = pos - i
        out.append(mono[i] * (1 - frac) + mono[i + 1] * frac)
        pos += step
    return out
