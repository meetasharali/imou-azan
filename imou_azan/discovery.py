"""Find IMOU cameras on the local network (port 554 + IMOU-style login realm)."""
import concurrent.futures as cf
import ipaddress
import socket

from . import rtsp


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _port_open(ip, port=554, timeout=0.6):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan(subnet=None, workers=96):
    """Return a list of {ip, serial, imou} for devices that answer like IMOU/Dahua cameras."""
    me = local_ip()
    net = ipaddress.ip_network(subnet or (me + "/24"), strict=False)
    hosts = [str(h) for h in net.hosts() if str(h) != me]
    with cf.ThreadPoolExecutor(workers) as ex:
        open_hosts = [h for h, ok in zip(hosts, ex.map(_port_open, hosts)) if ok]
    with cf.ThreadPoolExecutor(16) as ex:
        found = [r for r in ex.map(rtsp.probe, open_hosts) if r]
    # one camera can answer on two addresses (DHCP + factory 192.168.1.108): keep one per serial
    by_serial, result = {}, []
    for r in sorted(found, key=lambda r: (r["ip"].endswith(".108"), ipaddress.ip_address(r["ip"]))):
        key = r["serial"] or r["ip"]
        if key in by_serial:
            continue
        by_serial[key] = r
        result.append(r)
    return {"network": str(net), "me": me, "cameras": result}
