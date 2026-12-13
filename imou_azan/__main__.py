"""Run:  python -m imou_azan            (start the azan service + web page on port 8080)
        python -m imou_azan scan       (list IMOU cameras on this network)
        python -m imou_azan beep IP    (play 3 beeps on one camera; asks for its safety code)
        python -m imou_azan times      (show today's prayer times from the saved settings)
"""
import argparse
import datetime as dt
import getpass
import socket
import sys
import time

from . import __version__, audio, discovery, rtsp
from .engine import Engine


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imou-azan", description="Automatic azan through IMOU camera speakers")
    ap.add_argument("command", nargs="?", default="serve", choices=["serve", "scan", "beep", "times"])
    ap.add_argument("ip", nargs="?")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--data", help="folder for settings (default: per-user app folder)")
    a = ap.parse_args(argv)

    if a.command == "scan":
        r = discovery.scan()
        print(f"Network {r['network']} (this device: {r['me']})")
        for c in r["cameras"]:
            print(f"  {c['ip']:15}  serial {c['serial'] or '?'}")
        if not r["cameras"]:
            print("  No IMOU cameras found.")
        return
    if a.command == "beep":
        if not a.ip:
            sys.exit("Usage: python -m imou_azan beep CAMERA_IP")
        code = getpass.getpass("Safety code (from the camera sticker): ")
        print("Played %.1f s" % rtsp.play(a.ip, code, audio.beep_ulaw()))
        return

    eng = Engine(a.data)
    if a.command == "times":
        items, sunrise = eng.schedule()
        if not items:
            sys.exit("Location not set yet. Open the web page first.")
        for i in items:
            print(f"  {i['prayer']:8} {i['time'].strftime('%H:%M')}{'' if i['enabled'] else '  (off)'}")
        return

    eng.start()
    from .web import serve
    httpd = serve(eng, a.host, a.port)
    ip = discovery.local_ip()
    eng.log(f"imou-azan {__version__} - open http://{ip}:{a.port} on a phone or computer on this Wi-Fi")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
